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
        for payload in cases:
            self.drop(payload)
            client = FakeClient()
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

    def test_expired_without_ledger_rejected_no_apply(self):
        self.drop(envelope(ttl_seconds=1))
        client = FakeClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"},
                                     client, now=NOW + 10, key=KEY,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "rejected")
        self.assertEqual(client.calls, [])
        self.assertFalse((self.receipts / "job-1.json").exists())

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
        record = {"requester": "muse", "approver": "lee",
                  "job_id": "job-1", "project": "reel:demo",
                  "base_revision": REV,
                  "edits_digest": job_envelope.edits_digest(job()["edits"]),
                  "approved_at": NOW, "source": "chat approval"}
        path = Path(self.tmp.name) / "approval.json"
        path.write_text(json.dumps(record))
        self.assertEqual(job_envelope.load_approval_record(path, job()),
                         record)
        record["approver"] = ""
        path.write_text(json.dumps(record))
        with self.assertRaises(ValueError):
            job_envelope.load_approval_record(path, job())


if __name__ == "__main__":
    unittest.main()
