import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from studio import doctor, remote_runner

REV = "a" * 64


class FakeClient:
    def __init__(self, fail=False):
        self.calls = []
        self.fail = fail

    def edit_project(self, kind, name, revision, edits):
        self.calls.append((kind, name, revision, edits))
        if self.fail:
            raise ValueError("revision conflict")
        return {"revision": "b" * 64, "editor": "http://127.0.0.1:8770/editor?project=reel%3Ademo"}


def job(**over):
    base = {"job_id": "job-1", "kind": "reel", "name": "demo",
            "revision": REV, "edits": [{"index": 0, "caption": "새 자막"}]}
    base.update(over)
    return base


class RemoteRunnerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.inbox = Path(self.tmp.name) / "inbox"
        self.receipts = Path(self.tmp.name) / "receipts"
        self.inbox.mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def drop(self, payload, name="job-1.json"):
        (self.inbox / name).write_text(json.dumps(payload, ensure_ascii=False))

    def test_applies_allowlisted_job_and_receipts_revision(self):
        self.drop(job())
        client = FakeClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client)
        self.assertEqual(out[0]["status"], "applied")
        self.assertEqual(out[0]["applied_revision"], "b" * 64)
        self.assertEqual(len(client.calls), 1)
        # Idempotent: a second poll never applies the same job twice.
        out2 = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client)
        self.assertEqual(out2, [])
        self.assertEqual(len(client.calls), 1)

    def test_rejects_command_render_and_non_allowlisted(self):
        for payload in (job(command="rm -rf /"), job(render=True),
                        job(name="other"), job(revision="stale")):
            with self.assertRaises(ValueError):
                remote_runner.validate_job(payload, {"reel:demo"})

    def test_revision_conflict_is_failed_receipt_not_retry_loop(self):
        self.drop(job())
        client = FakeClient(fail=True)
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client)
        self.assertEqual(out[0]["status"], "failed")
        self.assertIn("revision conflict", out[0]["error"])
        self.assertEqual(remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client), [])
        self.assertEqual(len(client.calls), 1)

    def test_same_job_id_different_payload_rejected(self):
        self.drop(job())
        client = FakeClient()
        remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client)
        self.drop(job(edits=[{"index": 0, "caption": "다른 자막"}]))
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client)
        self.assertEqual(out[0]["status"], "rejected")
        self.assertEqual(len(client.calls), 1)


class DoctorTest(unittest.TestCase):
    def test_parse_major(self):
        self.assertEqual(doctor.parse_major("v24.22.1"), 24)
        self.assertEqual(doctor.parse_major("v20.1.0"), 20)
        self.assertIsNone(doctor.parse_major(None))

    def test_setup_script_selects_pinned_node(self):
        root = Path(__file__).resolve().parents[2]
        script = (root / "scripts" / "setup.sh").read_text()
        self.assertIn("nvm use", script)
        self.assertIn("fnm use", script)
        self.assertIn("doctor.py", script)


if __name__ == "__main__":
    unittest.main()
