"""Signed approval envelopes for remote Studio edit jobs (Phase 1).

Transport is untrusted: an envelope may travel through a Slack thread, a
synced folder, or any other channel. The Slack text itself is never the
authority to edit. Authority is the HMAC signature over an approval
record bound to the requester, approver, project, allowed edits (by
digest), base revision, unique job_id, and expiry. The Mac runner
verifies the envelope before applying anything, so a copied, edited,
expired, or unsigned job cannot change a project.

The shared key never lives in this repository. Keep it in a 0600 file
outside the checkout (or a credential vault) on both the minting side
and the Mac, and pass its path with --key-file / STUDIO_JOB_KEY_FILE.
"""
import argparse
import hashlib
import hmac
import json
import os
from pathlib import Path
import sys
import time

MAX_TTL_SECONDS = 7 * 24 * 3600
CLOCK_SKEW_SECONDS = 300


def canonical(obj):
    return json.dumps(obj, ensure_ascii=False, sort_keys=True,
                      separators=(",", ":")).encode("utf-8")


def edits_digest(edits):
    return hashlib.sha256(canonical(edits)).hexdigest()


def load_key(key_file=None):
    """Read the HMAC key from a file path or STUDIO_JOB_KEY_FILE."""
    path = key_file or os.environ.get("STUDIO_JOB_KEY_FILE")
    if not path:
        raise ValueError("키 파일이 필요합니다: --key-file 또는 STUDIO_JOB_KEY_FILE")
    key = Path(path).read_bytes().strip()
    if len(key) < 32:
        raise ValueError("키는 32바이트 이상이어야 합니다.")
    return key


def _sign(body, key):
    return hmac.new(key, canonical(body), hashlib.sha256).hexdigest()


def mint_envelope(job, requester, approver, key, ttl_seconds=24 * 3600,
                  now=None):
    """Wrap a validated job dict in a signed approval envelope."""
    if not requester or not approver:
        raise ValueError("requester와 approver가 필요합니다.")
    if not 0 < ttl_seconds <= MAX_TTL_SECONDS:
        raise ValueError(f"ttl은 1초~{MAX_TTL_SECONDS}초여야 합니다.")
    now = int(time.time() if now is None else now)
    body = {
        "v": 1,
        "job": job,
        "approval": {
            "requester": requester,
            "approver": approver,
            "project": f'{job["kind"]}:{job["name"]}',
            "base_revision": job["revision"],
            "edits_digest": edits_digest(job["edits"]),
            "job_id": job["job_id"],
            "issued_at": now,
            "expires_at": now + int(ttl_seconds),
        },
    }
    return {**body, "signature": _sign(body, key)}


def verify_envelope(envelope, key, now=None):
    """Return the inner job if the envelope is authentic and current.

    Raises ValueError with a specific reason otherwise. Callers must not
    apply anything when this raises.
    """
    if not isinstance(envelope, dict) or set(envelope) != {
            "v", "job", "approval", "signature"}:
        raise ValueError("봉투는 v·job·approval·signature만 포함해야 합니다.")
    if envelope["v"] != 1:
        raise ValueError("지원하지 않는 봉투 버전입니다.")
    body = {k: envelope[k] for k in ("v", "job", "approval")}
    signature = envelope["signature"]
    if not isinstance(signature, str) or not hmac.compare_digest(
            signature, _sign(body, key)):
        raise ValueError("서명이 일치하지 않습니다. 승인되지 않은 작업입니다.")
    job, approval = envelope["job"], envelope["approval"]
    if not isinstance(job, dict) or not isinstance(approval, dict):
        raise ValueError("job과 approval은 객체여야 합니다.")
    expected = {
        "project": f'{job.get("kind")}:{job.get("name")}',
        "base_revision": job.get("revision"),
        "edits_digest": edits_digest(job.get("edits")),
        "job_id": job.get("job_id"),
    }
    for field, value in expected.items():
        if approval.get(field) != value:
            raise ValueError(f"승인 기록의 {field}가 작업과 일치하지 않습니다.")
    if not approval.get("requester") or not approval.get("approver"):
        raise ValueError("승인 기록에 requester·approver가 없습니다.")
    issued, expires = approval.get("issued_at"), approval.get("expires_at")
    if not isinstance(issued, int) or not isinstance(expires, int) \
            or not 0 < expires - issued <= MAX_TTL_SECONDS:
        raise ValueError("승인 기록의 유효 기간이 잘못됐습니다.")
    now = time.time() if now is None else now
    if issued > now + CLOCK_SKEW_SECONDS:
        raise ValueError("아직 유효하지 않은 승인입니다(issued_at이 미래).")
    if now > expires:
        raise ValueError("만료된 승인입니다. 새로 승인받아 주세요.")
    return job


def is_envelope(obj):
    return isinstance(obj, dict) and "signature" in obj and "approval" in obj


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)
    mint = sub.add_parser("mint", help="job JSON을 서명된 승인 봉투로 감싸기")
    mint.add_argument("--job", required=True, help="job JSON 파일 경로")
    mint.add_argument("--requester", required=True)
    mint.add_argument("--approver", required=True)
    mint.add_argument("--ttl-hours", type=float, default=24)
    mint.add_argument("--key-file")
    verify = sub.add_parser("verify", help="봉투 검증만 수행")
    verify.add_argument("--envelope", required=True)
    verify.add_argument("--key-file")
    args = parser.parse_args(argv)
    key = load_key(args.key_file)
    if args.cmd == "mint":
        from studio.remote_runner import validate_job
        job = json.loads(Path(args.job).read_text())
        # Minting validates shape but not the Mac-side allowlist.
        validate_job(job, {f'{job.get("kind")}:{job.get("name")}'})
        envelope = mint_envelope(job, args.requester, args.approver, key,
                                 ttl_seconds=args.ttl_hours * 3600)
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
    else:
        envelope = json.loads(Path(args.envelope).read_text())
        job = verify_envelope(envelope, key)
        print(json.dumps({"ok": True, "job_id": job["job_id"],
                          "project": f'{job["kind"]}:{job["name"]}'},
                         ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except ValueError as exc:
        print(f"오류: {exc}", file=sys.stderr)
        raise SystemExit(1)
