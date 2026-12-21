import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from studio import job_envelope, remote_runner

REV = "a" * 64
KEY = b"k" * 48
NOW = 1_800_000_000


class FakeClient:
    def __init__(self):
        self.calls = []

    def edit_project(self, kind, name, revision, edits):
        self.calls.append((kind, name, revision, edits))
        return {"revision": "b" * 64}


def job(**over):
    base = {"job_id": "job-1", "kind": "reel", "name": "demo",
            "revision": REV, "edits": [{"index": 0, "caption": "새 자막"}]}
    base.update(over)
    return base


def envelope(**kw):
    return job_envelope.mint_envelope(job(), "muse", "lee", KEY, now=NOW, **kw)


class EnvelopeTest(unittest.TestCase):
    def test_roundtrip_binds_approval(self):
        env = envelope()
        self.assertEqual(env["approval"]["project"], "reel:demo")
        self.assertEqual(env["approval"]["base_revision"], REV)
        self.assertEqual(job_envelope.verify_envelope(env, KEY, now=NOW), job())

    def test_tampered_edits_or_approval_rejected(self):
        for mutate in (
                lambda e: e["job"].update(edits=[{"index": 0, "caption": "몰래"}]),
                lambda e: e["approval"].update(approver="mallory"),
                lambda e: e["approval"].update(expires_at=NOW + 999999),
                lambda e: e["job"].update(revision="c" * 64)):
            env = copy.deepcopy(envelope())
            mutate(env)
            with self.assertRaises(ValueError):
                job_envelope.verify_envelope(env, KEY, now=NOW)

    def test_expired_and_wrong_key_rejected(self):
        env = envelope(ttl_seconds=60)
        with self.assertRaises(ValueError):
            job_envelope.verify_envelope(env, KEY, now=NOW + 61)
        with self.assertRaises(ValueError):
            job_envelope.verify_envelope(env, b"x" * 48, now=NOW)


class RunnerEnvelopeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.inbox = Path(self.tmp.name) / "inbox"
        self.receipts = Path(self.tmp.name) / "receipts"
        self.inbox.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def drop(self, payload):
        (self.inbox / "job-1.json").write_text(
            json.dumps(payload, ensure_ascii=False))

    def run_runner(self, client, **kw):
        return remote_runner.run_once(self.inbox, self.receipts,
                                      {"reel:demo"}, client, now=NOW,
                                      key=KEY, require_envelope=True, **kw)

    def test_signed_envelope_applies_once_with_approval_receipt(self):
        self.drop(envelope())
        client = FakeClient()
        out = self.run_runner(client)
        self.assertEqual(out[0]["status"], "applied")
        self.assertEqual(out[0]["applied_revision"], "b" * 64)
        self.assertEqual(out[0]["approval"]["approver"], "lee")
        self.assertEqual(self.run_runner(client), [])
        self.assertEqual(len(client.calls), 1)

    def test_unsigned_expired_and_tampered_never_apply(self):
        cases = [job(), envelope(ttl_seconds=1)]
        tampered = copy.deepcopy(envelope())
        tampered["job"]["edits"] = [{"index": 0, "caption": "몰래"}]
        cases.append(tampered)

        class EmptyLedgerClient(FakeClient):
            def job_result(self, job_id):
                return {"job_status": "unknown"}

        for payload in cases:
            self.drop(payload)
            client = EmptyLedgerClient()
            # Expired case is evaluated after its ttl.
            out = remote_runner.run_once(
                self.inbox, self.receipts, {"reel:demo"}, client,
                now=NOW + 10, key=KEY, require_envelope=True)
            self.assertEqual(out[0]["status"], "rejected")
            self.assertEqual(client.calls, [])  # project untouched
            (self.receipts / "rejected" / "job-1.json").unlink()

    def test_envelope_without_key_rejected(self):
        self.drop(envelope())
        client = FakeClient()
        out = remote_runner.run_once(self.inbox, self.receipts,
                                     {"reel:demo"}, client, now=NOW)
        self.assertEqual(out[0]["status"], "rejected")
        self.assertEqual(client.calls, [])




class DotReviewFixTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.inbox = Path(self.tmp.name) / "inbox"
        self.receipts = Path(self.tmp.name) / "receipts"
        self.inbox.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def drop(self, payload):
        (self.inbox / "job-1.json").write_text(
            json.dumps(payload, ensure_ascii=False))

    def test_rejected_record_separate_then_valid_applies(self):
        self.drop(job())  # unsigned, require_envelope
        client = FakeClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "rejected")
        self.assertFalse((self.receipts / "job-1.json").exists())
        self.assertTrue((self.receipts / "rejected" / "job-1.json").exists())
        self.drop(envelope())
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "applied")
        self.assertEqual(len(client.calls), 1)

    def test_expired_query_only_recovers_applied_receipt(self):
        class LedgerClient(FakeClient):
            def job_result(self, job_id):
                return {"job_status": "applied",
                        "applied_revision": "b" * 64,
                        "job_digest": remote_runner.job_digest(job())}
        self.drop(envelope(ttl_seconds=1))
        client = LedgerClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW + 10, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "applied")
        self.assertTrue(out[0]["recovered"])
        self.assertEqual(client.calls, [])  # never re-applied

    def test_expired_without_ledger_retries_query_not_rejected(self):
        # No ledger query means applied-or-not is unconfirmed: retry
        # the query, do not record an expiry rejection (dot, PR #14).
        self.drop(envelope(ttl_seconds=1))
        client = FakeClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW + 10, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "retrying")
        self.assertEqual(client.calls, [])
        self.assertFalse((self.receipts / "job-1.json").exists())
        self.assertFalse((self.receipts / "rejected" / "job-1.json").exists())

    def test_expired_confirmed_empty_ledger_rejected_no_apply(self):
        class EmptyLedgerClient(FakeClient):
            def job_result(self, job_id):
                return {"job_status": "unknown"}
        self.drop(envelope(ttl_seconds=1))
        client = EmptyLedgerClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW + 10, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "rejected")
        self.assertEqual(client.calls, [])
        self.assertFalse((self.receipts / "job-1.json").exists())

    def test_expired_ledger_transient_failure_retries_then_recovers(self):
        from urllib.error import URLError

        class FlakyLedgerClient(FakeClient):
            def __init__(self):
                super().__init__()
                self.queries = 0

            def job_result(self, job_id):
                self.queries += 1
                if self.queries == 1:
                    raise URLError("connection refused")
                return {"job_status": "applied",
                        "applied_revision": "b" * 64,
                        "job_digest": remote_runner.job_digest(job())}
        self.drop(envelope(ttl_seconds=1))
        client = FlakyLedgerClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW + 10, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "retrying")
        self.assertFalse((self.receipts / "rejected" / "job-1.json").exists())
        # After backoff the query is retried and the receipt recovered.
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW + 1000, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "applied")
        self.assertTrue(out[0]["recovered"])
        self.assertEqual(client.calls, [])

    def test_expiry_rechecked_immediately_before_edit(self):
        # Valid at scan start, expired by the edit call: never applied.
        class EmptyLedgerClient(FakeClient):
            def job_result(self, job_id):
                return {"job_status": "unknown"}
        self.drop(envelope(ttl_seconds=60))
        client = EmptyLedgerClient()
        out = remote_runner.run_once(
            self.inbox, self.receipts, {"reel:demo"}, client, now=NOW,
            key=KEY, require_envelope=True, clock=lambda: NOW + 61)
        self.assertEqual(out[0]["status"], "rejected")
        self.assertEqual(client.calls, [])

    def test_default_path_expiry_mid_scan_never_edits(self):
        # Regression (dot, PR #14 a0b819a): the CLI passes neither
        # now nor clock, so fresh_now() must re-read the wall clock
        # before the edit. The first job's edit takes >1s; the second
        # envelope (ttl 1s) expires during the scan and must not edit.
        import time as time_mod

        class SlowFirstClient(FakeClient):
            def job_result(self, job_id):
                return {"job_status": "unknown"}

            def edit_project(self, kind, name, revision, edits):
                if not self.calls:
                    time_mod.sleep(1.2)
                return super().edit_project(kind, name, revision, edits)

        real_now = int(time_mod.time())
        first = job_envelope.mint_envelope(
            job(job_id="job-0"), "muse", "lee", KEY, now=real_now,
            ttl_seconds=3600)
        second = job_envelope.mint_envelope(
            job(job_id="job-1"), "muse", "lee", KEY, now=real_now,
            ttl_seconds=1)
        (self.inbox / "job-0.json").write_text(json.dumps(first))
        (self.inbox / "job-1.json").write_text(json.dumps(second))
        client = SlowFirstClient()
        out = remote_runner.run_once(self.inbox, self.receipts,
                                     {"reel:demo"}, client, key=KEY,
                                     require_envelope=True)
        by_id = {r["job_id"]: r["status"] for r in out}
        self.assertEqual(by_id["job-0"], "applied")
        self.assertEqual(by_id["job-1"], "rejected")
        self.assertEqual(len(client.calls), 1)  # expired job never edited

    def test_stale_revision_envelope_fails_project_unchanged(self):
        import io
        from urllib.error import HTTPError

        class StaleClient(FakeClient):
            def __init__(self):
                super().__init__()
                self.project_revision = "c" * 64  # newer than envelope base

            def edit_project(self, kind, name, revision, edits):
                self.calls.append((kind, name, revision, edits))
                body = json.dumps(
                    {"error": "revision conflict"}).encode()
                raise HTTPError("http://127.0.0.1", 409, "conflict", {},
                                io.BytesIO(body))
        self.drop(envelope())
        client = StaleClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "failed")
        self.assertEqual(client.project_revision, "c" * 64)

    def test_load_key_enforces_0600_and_outside_repo(self):
        import os
        key_file = Path(self.tmp.name) / "key"
        key_file.write_bytes(KEY)
        os.chmod(key_file, 0o644)
        with self.assertRaises(ValueError):
            job_envelope.load_key(str(key_file))
        os.chmod(key_file, 0o600)
        self.assertEqual(job_envelope.load_key(str(key_file)), KEY)
        inside = Path(__file__).resolve().parents[1] / "key.tmp"
        inside.write_bytes(KEY)
        os.chmod(inside, 0o600)
        try:
            with self.assertRaises(ValueError):
                job_envelope.load_key(str(inside))
        finally:
            inside.unlink()

    def test_approval_record_must_bind_job(self):
        import os
        record = {"requester": "muse", "approver": "lee",
                  "job_id": "job-1", "project": "reel:demo",
                  "base_revision": REV,
                  "edits_digest": job_envelope.edits_digest(job()["edits"]),
                  "approved_at": NOW, "source": "chat approval"}
        store = Path(self.tmp.name) / "approvals"
        store.mkdir()
        os.chmod(store, 0o700)
        path = store / "approval.json"
        path.write_text(json.dumps(record))
        os.chmod(path, 0o600)
        self.assertEqual(
            job_envelope.load_approval_record(path, job(),
                                              approval_store=str(store)),
            record)
        record["approver"] = ""
        path.write_text(json.dumps(record))
        os.chmod(path, 0o600)
        with self.assertRaises(ValueError):
            job_envelope.load_approval_record(path, job(),
                                              approval_store=str(store))

    def test_approval_record_outside_trusted_store_refused(self):
        # Provenance: an arbitrary JSON file is not an approval record,
        # however well it binds the job (dot review, PR #14).
        import os
        record = {"requester": "muse", "approver": "lee",
                  "job_id": "job-1", "project": "reel:demo",
                  "base_revision": REV,
                  "edits_digest": job_envelope.edits_digest(job()["edits"]),
                  "approved_at": NOW, "source": "chat approval"}
        store = Path(self.tmp.name) / "approvals"
        store.mkdir()
        os.chmod(store, 0o700)
        outside = Path(self.tmp.name) / "approval.json"
        outside.write_text(json.dumps(record))
        os.chmod(outside, 0o600)
        with self.assertRaises(ValueError):
            job_envelope.load_approval_record(outside, job(),
                                              approval_store=str(store))
        # No store configured at all: refuse rather than trust the file.
        with self.assertRaises(ValueError):
            job_envelope.load_approval_record(outside, job())
        # World-readable store or record: refuse.
        inside = store / "approval.json"
        inside.write_text(json.dumps(record))
        os.chmod(inside, 0o644)
        with self.assertRaises(ValueError):
            job_envelope.load_approval_record(inside, job(),
                                              approval_store=str(store))
        os.chmod(inside, 0o600)
        os.chmod(store, 0o755)
        with self.assertRaises(ValueError):
            job_envelope.load_approval_record(inside, job(),
                                              approval_store=str(store))


if __name__ == "__main__":
    unittest.main()
