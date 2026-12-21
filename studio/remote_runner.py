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
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time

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


def run_once(inbox, receipts, allowlist, client):
    """Apply every new job in inbox once. Return a list of receipts."""
    inbox, receipts = Path(inbox), Path(receipts)
    out = []
    if not inbox.is_dir():
        return out
    for path in sorted(inbox.glob("*.json")):
        try:
            raw = path.read_bytes()
            if len(raw) > MAX_JOB_BYTES:
                raise ValueError("작업 파일은 64KiB 이하여야 합니다.")
            job = validate_job(json.loads(raw), allowlist)
        except (OSError, ValueError) as exc:
            # Unparseable/unsafe jobs get a failed receipt keyed by file
            # stem when possible, so they are not retried forever.
            stem = path.stem if JOB_ID.fullmatch(path.stem) else "invalid-" + hashlib.sha256(path.name.encode()).hexdigest()[:16]
            receipt = {"job_id": stem, "status": "rejected", "error": str(exc)}
            _, created = write_receipt(receipts, receipt)
            if created:
                out.append(receipt)
            continue
        existing = receipts / (job["job_id"] + ".json")
        if existing.exists():
            try:
                prior = json.loads(existing.read_text())
            except (OSError, ValueError):
                prior = {}
            if prior.get("job_digest") not in (None, job_digest(job)):
                receipt = {"job_id": job["job_id"], "status": "rejected",
                           "error": "같은 job_id로 다른 작업이 이미 접수됐습니다."}
                out.append(receipt)
            continue  # idempotent: never apply twice
        try:
            result = client.edit_project(job["kind"], job["name"], job["revision"], job["edits"])
            receipt = {"job_id": job["job_id"], "status": "applied",
                       "job_digest": job_digest(job),
                       "project": f'{job["kind"]}:{job["name"]}',
                       "applied_revision": result.get("revision"),
                       "editor": result.get("editor")}
            if not receipt["applied_revision"]:
                receipt.update(status="failed", error="스튜디오가 적용된 revision을 반환하지 않았습니다.")
        except Exception as exc:  # revision conflict, server down, bad edit
            receipt = {"job_id": job["job_id"], "status": "failed",
                       "job_digest": job_digest(job),
                       "project": f'{job["kind"]}:{job["name"]}',
                       "error": str(exc)[:500]}
        _, created = write_receipt(receipts, receipt)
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
    while True:
        for receipt in run_once(args.inbox, args.receipts, allowlist, client):
            print(json.dumps(receipt, ensure_ascii=False), flush=True)
        if not args.interval:
            return 0
        time.sleep(max(1.0, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
