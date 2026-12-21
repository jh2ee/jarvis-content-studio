"""Mac-side outbound runner for approved Studio edit jobs.

Slack/cloud agents cannot reach a Mac's loopback Studio, and the Studio
port must never be exposed. This runner inverts the direction: it runs on
the Mac, polls an approved local inbox directory (for example a synced
folder the owner controls), and applies only structured edit jobs through
the loopback Studio client.

Safety contract (agreed in #jarvis-hq, 2026-12-20):
- A job is data, never a command. Only {job_id, kind, name, revision,
  edits} is accepted; shell/render/publish fields are rejected.
- Projects must be on an explicit allowlist given on the command line.
- The expected revision must match, so a stale job cannot overwrite
  newer work (the Studio server enforces this; the runner records it).
- job_id is idempotent: a receipt is written atomically, and a job whose
  receipt already exists is never applied twice. Success is only the
  receipt carrying the applied revision returned by Studio.
- A 409 carrying ``pending_job_id`` (an earlier job for the same
  project is still prepared/unsettled) is retryable, not a permanent
  revision conflict: it backs off and retries like a transient
  failure. A plain revision-conflict 409 stays terminal. A job the
  owner cancelled in the UI while it was confirmed unapplied comes
  back as ``cancelled`` and is never applied on resend.
- Envelope verification stage only: authenticated delivery transport
  and receipt return are a separate follow-up. Jobs may arrive as
  signed approval envelopes
  (studio/job_envelope.py) over an untrusted channel such as a Slack
  thread. The channel text is never authority; the runner verifies
  the HMAC signature, the approval binding (requester, project,
  edits digest, base revision, job_id), and expiry before applying —
  and again immediately before the edit call. An expired envelope is
  query-only: a confirmed empty ledger is an expiry rejection, while
  a ledger query failure retries the query instead of rejecting.
  With require_envelope, unsigned plain jobs are rejected outright.
- Transient failures (Studio down, timeout, HTTP 5xx) never write a
  terminal receipt: an attempt record with backoff is kept and the job
  is retried after Studio recovers. A lost response is ambiguous, so
  before any re-apply the runner asks Studio's job ledger
  (GET /api/tools/job-result) whether this job_id already applied and
  recovers that applied revision instead of editing twice. Only
  permanent failures (bad edit, revision conflict, other HTTP 4xx)
  get a terminal "failed" receipt. Terminal "failed" receipts left by
  older versions for transient-looking errors are retried the same way.
"""
import argparse
import hashlib
import inspect
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError

JOB_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}")
REVISION = re.compile(r"[a-f0-9]{64}")
MAX_JOB_BYTES = 65536


def validate_job(job, allowlist):
    if not isinstance(job, dict) or set(job) != {"job_id", "kind", "name", "revision", "edits"}:
        raise ValueError("작업은 job_id·kind·name·revision·edits만 포함해야 합니다. 명령·렌더·게시는 허용되지 않습니다.")
    if not isinstance(job["job_id"], str) or not JOB_ID.fullmatch(job["job_id"]):
        raise ValueError("job_id 형식이 잘못됐습니다.")
    if job["kind"] not in ("reel", "card"):
        raise ValueError("kind는 reel 또는 card여야 합니다.")
    if not isinstance(job["name"], str) or not SLUG.fullmatch(job["name"]):
        raise ValueError("프로젝트 이름 형식이 잘못됐습니다.")
    if f'{job["kind"]}:{job["name"]}' not in allowlist:
        raise ValueError(f'허용 목록에 없는 프로젝트입니다: {job["kind"]}:{job["name"]}')
    if not isinstance(job["revision"], str) or not REVISION.fullmatch(job["revision"]):
        raise ValueError("revision은 현재 프로젝트의 64자리 해시여야 합니다.")
    if not isinstance(job["edits"], list) or not 1 <= len(job["edits"]) <= 30:
        raise ValueError("edits는 1~30개 목록이어야 합니다.")
    return job


def job_digest(job):
    raw = json.dumps(job, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def write_receipt(receipts, receipt):
    receipts = Path(receipts)
    receipts.mkdir(parents=True, exist_ok=True)
    target = receipts / (receipt["job_id"] + ".json")
    if target.exists():
        return target, False
    data = json.dumps(receipt, ensure_ascii=False, indent=2).encode("utf-8")
    with tempfile.NamedTemporaryFile(dir=receipts, delete=False) as f:
        tmp = f.name
        try:
            f.write(data)
            f.close()
            os.link(tmp, target)  # fails if another runner won the race
        except FileExistsError:
            return target, False
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)
    return target, True


def write_rejected(receipts, record, source_digest):
    """Write a rejection record separate from formal receipts.

    A rejection must never occupy receipts/<job_id>.json: a later valid
    job with the same job_id (re-approved after expiry, fixed edits)
    has to be able to apply and write the formal receipt.
    """
    folder = Path(receipts) / "rejected"
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (record["job_id"] + ".json")
    if target.exists():
        prior = _read_json(target)
        if prior.get("source_digest") == source_digest:
            return target, False
    data = {**record, "source_digest": source_digest}
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    os.replace(tmp, target)
    return target, True


TRANSIENT_MARKERS = ("connection refused", "timed out", "timeout",
                     "urlopen error", "temporarily unavailable",
                     "connection reset", "broken pipe", "eof occurred",
                     "적용된 revision을 반환하지 않았습니다")


def _error_payload(exc):
    """Parsed JSON body of an HTTPError, {} when unavailable. Cached."""
    if not isinstance(exc, HTTPError):
        return {}
    payload = getattr(exc, "_studio_payload", None)
    if payload is None:
        payload = {}
        try:
            raw = exc.read() if exc.fp is not None else b""
            parsed = json.loads(raw.decode("utf-8")) if raw else {}
            if isinstance(parsed, dict):
                payload = parsed
        except Exception:
            payload = {}
        exc._studio_payload = payload
    return payload


def is_transient(exc):
    """True when retrying later can succeed (Studio down / 5xx / lost reply).

    A 409 with pending_job_id means an earlier job for the project is
    still prepared and unsettled; that clears once the earlier job is
    retried or cancelled, so it must not terminally fail this job the
    way a plain revision-conflict 409 does.
    """
    if isinstance(exc, HTTPError):
        if exc.code == 409:
            payload = _error_payload(exc)
            return bool(payload.get("pending_job_id")) or payload.get("retryable") is True
        return exc.code in (408, 429) or exc.code >= 500
    if isinstance(exc, (URLError, TimeoutError, ConnectionError)):
        return True
    if isinstance(exc, OSError):
        return True
    return False


def _legacy_transient(prior):
    if prior.get("status") != "failed":
        return False
    error = str(prior.get("error", "")).lower()
    return any(marker in error for marker in TRANSIENT_MARKERS)


def _attempt_path(receipts, job_id):
    return Path(receipts) / (job_id + ".attempt.json")


def _read_json(path):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return {}


def _write_attempt(receipts, job, error, now):
    path = _attempt_path(receipts, job["job_id"])
    prior = _read_json(path)
    attempts = int(prior.get("attempts", 0)) + 1
    backoff = min(300.0, 5.0 * (2 ** min(attempts - 1, 6)))
    record = {"job_id": job["job_id"], "status": "retrying",
              "job_digest": job_digest(job),
              "project": f'{job["kind"]}:{job["name"]}',
              "attempts": attempts, "last_error": str(error)[:500],
              "next_retry_at": now + backoff}
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2))
    os.replace(tmp, path)
    return record


class LedgerUnavailableError(RuntimeError):
    """The ledger could not be asked, so applied-or-not is unconfirmed.

    Distinct from a confirmed "no applied record": callers handling an
    expired envelope must retry the query, not record a rejection.
    """


def _recover_applied(client, job):
    """Ask Studio's ledger; return an applied receipt or None.

    None means the ledger confirmed there is no applied record
    (unknown / prepared but not saved), so applying (again) is safe:
    the server itself dedupes by job_id. If the ledger cannot be
    asked at all, LedgerUnavailableError is raised instead of
    pretending the history was confirmed empty.
    """
    query = getattr(client, "job_result", None)
    if query is None:
        raise LedgerUnavailableError("원장 조회 수단이 없어 적용 이력을 확인할 수 없습니다.")
    result = query(job["job_id"])  # may raise transient errors
    if isinstance(result, dict) and result.get("job_status") == "cancelled":
        # Owner cancelled it in the UI while confirmed unapplied; the
        # tombstone means a resend must never apply it.
        return {"job_id": job["job_id"], "status": "cancelled",
                "job_digest": job_digest(job),
                "project": f'{job["kind"]}:{job["name"]}',
                "error": "미적용 확인 후 UI에서 취소된 작업입니다."}
    if isinstance(result, dict) and result.get("job_status") == "applied" \
            and result.get("applied_revision"):
        if result.get("job_digest") not in (None, job_digest(job)):
            raise ValueError("같은 job_id로 다른 작업이 이미 적용됐습니다.")
        return {"job_id": job["job_id"], "status": "applied",
                "job_digest": job_digest(job),
                "project": f'{job["kind"]}:{job["name"]}',
                "applied_revision": result["applied_revision"],
                "recovered": True}
    return None


def run_once(inbox, receipts, allowlist, client, now=None, key=None,
             require_envelope=False, clock=None):
    """Apply every new job in inbox once. Return receipts/attempt records.

    ``clock`` (callable returning epoch seconds) is consulted again
    immediately before each edit call, so an envelope that expires
    between scan start and the edit is never applied.
    """
    inbox, receipts = Path(inbox), Path(receipts)
    explicit_now = now is not None
    if now is None:
        now = clock() if clock is not None else time.time()
    out = []

    def fresh_now():
        if clock is not None:
            return clock()
        if explicit_now:
            # Deterministic caller (tests): the supplied scan time is
            # the intended "now" for the whole run.
            return now
        # Operational default (CLI passes neither now nor clock):
        # re-read the wall clock so an envelope expiring mid-scan is
        # caught immediately before the edit call.
        return time.time()

    def expired_outcome(job, approval, source_path):
        """Query-only handling for an authentic but expired envelope.

        Never edits. A ledger answer of "applied" recovers the formal
        receipt; a confirmed "no applied record" is an expiry
        rejection; a ledger query failure (transient or unavailable)
        is neither — it records a retry attempt so the query is
        retried instead of telling the owner to re-approve blindly.
        """
        existing = receipts / (job["job_id"] + ".json")
        if existing.exists():
            return
        attempt = _read_json(_attempt_path(receipts, job["job_id"]))
        if attempt.get("next_retry_at", 0) > now:
            return  # ledger query backoff still running
        try:
            recovered = _recover_applied(client, job)
        except Exception as exc:
            out.append(_write_attempt(
                receipts, job,
                f"만료 봉투 원장 조회 실패(재시도 예정): {exc}", now))
            return
        _attempt_path(receipts, job["job_id"]).unlink(missing_ok=True)
        if recovered is not None:
            if approval is not None:
                recovered = {**recovered, "approval": {
                    k: approval.get(k) for k in
                    ("requester", "approver", "expires_at")}}
            _, created = write_receipt(receipts, recovered)
            if created:
                out.append(recovered)
        else:
            receipt = {"job_id": job["job_id"], "status": "rejected",
                       "error": "만료된 승인입니다. 새로 승인받아 주세요."}
            source = hashlib.sha256(source_path.read_bytes()).hexdigest()
            _, created = write_rejected(receipts, receipt, source)
            if created:
                out.append(receipt)
    if not inbox.is_dir():
        return out
    for path in sorted(inbox.glob("*.json")):
        if path.name.endswith(".attempt.json"):
            continue
        approval = None
        expired_job = None
        envelope_obj = None
        try:
            raw = path.read_bytes()
            if len(raw) > MAX_JOB_BYTES:
                raise ValueError("작업 파일은 64KiB 이하여야 합니다.")
            parsed = json.loads(raw)
            from studio.job_envelope import (ExpiredEnvelopeError,
                                             authenticate_envelope,
                                             is_envelope, verify_envelope)
            if is_envelope(parsed):
                envelope_obj = parsed
                if key is None:
                    raise ValueError("서명된 봉투인데 검증 키가 없습니다(--key-file).")
                try:
                    job = verify_envelope(parsed, key, now=now)
                except ExpiredEnvelopeError:
                    # Authentic but expired: never apply. Query-only
                    # recovery of an already-applied receipt below.
                    expired_job = validate_job(
                        authenticate_envelope(parsed, key, now=now,
                                              check_expiry=False), allowlist)
                    approval = parsed["approval"]
                    job = expired_job
                else:
                    approval = parsed["approval"]
            elif require_envelope:
                raise ValueError("서명 없는 작업은 거부됩니다. 승인 봉투가 필요합니다.")
            job = validate_job(job if approval is not None else parsed,
                               allowlist)
        except (OSError, ValueError) as exc:
            # Unparseable/unsafe jobs get a rejected receipt keyed by file
            # stem when possible, so they are not retried forever.
            stem = path.stem if JOB_ID.fullmatch(path.stem) else "invalid-" + hashlib.sha256(path.name.encode()).hexdigest()[:16]
            try:
                inner = json.loads(path.read_bytes())
                cand = (inner.get("job") or inner).get("job_id")
                if isinstance(cand, str) and JOB_ID.fullmatch(cand):
                    stem = cand
            except Exception:
                pass
            receipt = {"job_id": stem, "status": "rejected", "error": str(exc)}
            source = hashlib.sha256(path.read_bytes()).hexdigest() \
                if path.exists() else stem
            _, created = write_rejected(receipts, receipt, source)
            if created:
                out.append(receipt)
            continue
        digest = job_digest(job)
        if expired_job is not None:
            # Query-only: recover a formal receipt if Studio's ledger
            # says this job already applied before expiry. Never edit.
            expired_outcome(job, approval, path)
            continue
        existing = receipts / (job["job_id"] + ".json")
        ambiguous = _attempt_path(receipts, job["job_id"]).exists()
        if existing.exists():
            prior = _read_json(existing)
            if prior.get("job_digest") not in (None, digest):
                out.append({"job_id": job["job_id"], "status": "rejected",
                            "error": "같은 job_id로 다른 작업이 이미 접수됐습니다."})
                continue
            if not _legacy_transient(prior):
                continue  # terminal receipt: never apply twice
            # Older versions terminally failed transient errors; reopen.
            ambiguous = True
            existing.unlink()
        attempt = _read_json(_attempt_path(receipts, job["job_id"]))
        if attempt.get("next_retry_at", 0) > now:
            continue  # backoff: Studio was down moments ago
        if ambiguous:
            # A previous attempt may have applied while its response was
            # lost. Recover from the ledger instead of editing twice.
            try:
                recovered = _recover_applied(client, job)
            except Exception as exc:
                if is_transient(exc):
                    out.append(_write_attempt(receipts, job, exc, now))
                    continue
                recovered = None
            if recovered is not None:
                _, created = write_receipt(receipts, recovered)
                _attempt_path(receipts, job["job_id"]).unlink(missing_ok=True)
                if created:
                    out.append(recovered)
                continue
        if envelope_obj is not None:
            # Expiry is re-checked immediately before the edit call,
            # not only at scan start: a long scan must not apply an
            # envelope that expired while earlier jobs were processed.
            from studio.job_envelope import (ExpiredEnvelopeError,
                                             verify_envelope)
            try:
                verify_envelope(envelope_obj, key, now=fresh_now())
            except ExpiredEnvelopeError:
                expired_outcome(job, approval, path)
                continue
        try:
            if "job_id" in inspect.signature(client.edit_project).parameters:
                result = client.edit_project(job["kind"], job["name"],
                                             job["revision"], job["edits"],
                                             job_id=job["job_id"],
                                             job_digest=digest)
            else:  # older/fake clients without the job contract
                result = client.edit_project(job["kind"], job["name"],
                                             job["revision"], job["edits"])
            if not result.get("revision"):
                # Applied-or-not is unknown without a revision: ask the
                # ledger now, otherwise retry later (never terminal).
                recovered = None
                try:
                    recovered = _recover_applied(client, job)
                except Exception:
                    recovered = None
                if recovered is None:
                    out.append(_write_attempt(
                        receipts, job,
                        "스튜디오가 적용된 revision을 반환하지 않았습니다.", now))
                    continue
                receipt = recovered
            else:
                receipt = {"job_id": job["job_id"], "status": "applied",
                           "job_digest": digest,
                           "project": f'{job["kind"]}:{job["name"]}',
                           "applied_revision": result["revision"],
                           "editor": result.get("editor")}
        except Exception as exc:
            payload = _error_payload(exc)
            detail = payload.get("error") or str(exc)
            if payload.get("pending_job_id"):
                detail = f"{detail} (pending_job_id={payload['pending_job_id']})"
            if is_transient(exc):
                out.append(_write_attempt(receipts, job, detail, now))
                continue
            receipt = {"job_id": job["job_id"],
                       "status": "cancelled" if payload.get("job_status") == "cancelled" else "failed",
                       "job_digest": digest,
                       "project": f'{job["kind"]}:{job["name"]}',
                       "error": str(detail)[:500]}
        if approval is not None:
            receipt = {**receipt, "approval": {
                k: approval.get(k) for k in
                ("requester", "approver", "expires_at")}}
        _, created = write_receipt(receipts, receipt)
        _attempt_path(receipts, job["job_id"]).unlink(missing_ok=True)
        if created:
            out.append(receipt)
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inbox", required=True, help="approved local job inbox directory")
    parser.add_argument("--receipts", required=True, help="receipt output directory")
    parser.add_argument("--allow", action="append", required=True,
                        help="allowed project as reel:<name> or card:<name> (repeatable)")
    parser.add_argument("--port", type=int, default=8770)
    parser.add_argument("--key-file",
                        help="envelope HMAC key file (outside the repo)")
    parser.add_argument("--require-envelope", action="store_true",
                        help="reject unsigned plain jobs")
    parser.add_argument("--interval", type=float, default=0,
                        help="poll seconds; 0 runs once and exits")
    args = parser.parse_args(argv)
    allowlist = set()
    for item in args.allow:
        kind, _, name = item.partition(":")
        if kind not in ("reel", "card") or not SLUG.fullmatch(name):
            parser.error(f"--allow 형식은 reel:<name> 또는 card:<name>입니다: {item}")
        allowlist.add(item)
    from studio.studioctl import StudioClient
    client = StudioClient(args.port)
    key = None
    if args.key_file or args.require_envelope:
        from studio.job_envelope import load_key
        key = load_key(args.key_file)
    while True:
        for receipt in run_once(args.inbox, args.receipts, allowlist, client,
                                key=key,
                                require_envelope=args.require_envelope):
            print(json.dumps(receipt, ensure_ascii=False), flush=True)
        if not args.interval:
            return 0
        time.sleep(max(1.0, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
