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


class TransientRetryTest(unittest.TestCase):
    """dot PR #11 review: Studio down must not terminally skip a job."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.inbox = Path(self.tmp.name) / "inbox"
        self.receipts = Path(self.tmp.name) / "receipts"
        self.inbox.mkdir()
        (self.inbox / "job-1.json").write_text(json.dumps(job(), ensure_ascii=False))

    def tearDown(self):
        self.tmp.cleanup()

    def test_connection_refused_then_recovery_applies_once(self):
        from urllib.error import URLError

        class FlakyClient:
            def __init__(self):
                self.calls = 0
                self.applied = 0

            def edit_project(self, kind, name, revision, edits, job_id=None, job_digest=None):
                self.calls += 1
                if self.calls == 1:
                    raise URLError(ConnectionRefusedError(111, "Connection refused"))
                self.applied += 1
                return {"revision": "b" * 64}

            def job_result(self, job_id):
                return {"job_id": job_id, "job_status": "unknown"}

        client = FlakyClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=1000.0)
        self.assertEqual(out[0]["status"], "retrying")
        self.assertFalse((self.receipts / "job-1.json").exists())  # no terminal receipt
        # Backoff: an immediate poll does not hammer a down Studio.
        self.assertEqual(remote_runner.run_once(
            self.inbox, self.receipts, {"reel:demo"}, client, now=1001.0), [])
        self.assertEqual(client.calls, 1)
        # Studio recovers: same job applies, exactly once.
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=2000.0)
        self.assertEqual(out[0]["status"], "applied")
        self.assertEqual(client.applied, 1)
        self.assertEqual(remote_runner.run_once(
            self.inbox, self.receipts, {"reel:demo"}, client, now=3000.0), [])
        self.assertEqual(client.applied, 1)

    def test_lost_response_recovers_from_ledger_without_reapplying(self):
        from urllib.error import URLError

        class LostReplyClient:
            def __init__(self):
                self.edit_calls = 0

            def edit_project(self, kind, name, revision, edits, job_id=None, job_digest=None):
                self.edit_calls += 1
                raise URLError(TimeoutError("timed out"))  # applied, reply lost

            def job_result(self, job_id):
                return {"job_id": job_id, "job_status": "applied",
                        "applied_revision": "c" * 64,
                        "job_digest": remote_runner.job_digest(job())}

        client = LostReplyClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=1000.0)
        self.assertEqual(out[0]["status"], "retrying")
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=2000.0)
        self.assertEqual(out[0]["status"], "applied")
        self.assertTrue(out[0]["recovered"])
        self.assertEqual(out[0]["applied_revision"], "c" * 64)
        self.assertEqual(client.edit_calls, 1)  # never edited twice

    def test_legacy_terminal_failed_transient_receipt_is_retried(self):
        self.receipts.mkdir()
        (self.receipts / "job-1.json").write_text(json.dumps({
            "job_id": "job-1", "status": "failed",
            "job_digest": remote_runner.job_digest(job()),
            "error": "<urlopen error [Errno 111] Connection refused>"}))
        client = FakeClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=1000.0)
        self.assertEqual(out[0]["status"], "applied")
        self.assertEqual(len(client.calls), 1)

    def test_http_409_is_terminal_failed(self):
        from urllib.error import HTTPError

        class ConflictClient:
            def __init__(self):
                self.calls = 0

            def edit_project(self, kind, name, revision, edits, job_id=None, job_digest=None):
                self.calls += 1
                raise HTTPError("http://127.0.0.1", 409, "conflict", None, None)

        client = ConflictClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=1000.0)
        self.assertEqual(out[0]["status"], "failed")
        self.assertEqual(remote_runner.run_once(
            self.inbox, self.receipts, {"reel:demo"}, client, now=2000.0), [])
        self.assertEqual(client.calls, 1)


class JobLedgerTest(unittest.TestCase):
    """Server ledger: crash between save and finalize stays decidable."""

    def setUp(self):
        from studio import agent_edit, server
        self.server, self.agent_edit = server, agent_edit
        self.tmp = tempfile.TemporaryDirectory()
        self.path = str(Path(self.tmp.name) / "demo.json")
        Path(self.path).write_text('{"scenes": []}')
        self.expected = agent_edit.revision('{"scenes": []}')
        self.old_ledger = server.JOB_LEDGER
        server.JOB_LEDGER = str(Path(self.tmp.name) / "ledger.json")
        self.updates = 0

    def tearDown(self):
        self.server.JOB_LEDGER = self.old_ledger
        self.tmp.cleanup()

    def update(self, text):
        self.updates += 1
        return '{"scenes": [{"caption": "새 자막"}]}'

    def apply(self):
        return self.server.apply_job_revision(
            self.path, self.expected, self.update, "job-1", "d" * 64, "reel:demo")

    def test_reapply_same_job_recovers_without_second_edit(self):
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (200, "applied"))
        code, payload = self.apply()  # lost response, runner retries
        self.assertEqual(code, 200)
        self.assertTrue(payload["recovered"])
        self.assertEqual(self.updates, 1)

    def test_crash_after_save_before_finalize_is_applied(self):
        code, payload = self.apply()
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        ledger["job-1"]["state"] = "prepared"  # crash before finalize
        Path(self.server.JOB_LEDGER).write_text(json.dumps(ledger))
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (200, "applied"))
        self.assertEqual(self.updates, 1)

    def test_crash_after_prepare_before_save_applies_on_retry(self):
        applied_text = '{"scenes": [{"caption": "새 자막"}]}'
        Path(self.server.JOB_LEDGER).write_text(json.dumps({"job-1": {
            "job_id": "job-1", "job_digest": "d" * 64, "project": "reel:demo",
            "expected_revision": self.expected,
            "applied_revision": self.agent_edit.revision(applied_text),
            "state": "prepared"}}))
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (200, "applied"))
        self.assertEqual(Path(self.path).read_text(), applied_text)

    def editor_save(self, expected, text):
        handler = self.server.H.__new__(self.server.H)
        handler.send_json = lambda payload, code=200: (code, payload)
        return handler.save_revision(self.path, expected, lambda _: text,
                                     project="reel:demo")

    def test_prepared_finalized_by_editor_save_then_job_recovers(self):
        # dot PR #11 re-review: runner save succeeds, crash before the
        # ledger finalize, editor saves normally (200), then the job is
        # re-queried/resent. The receipt must not be lost to 409/prepared.
        code, payload = self.apply()
        applied_revision = payload["revision"]
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        ledger["job-1"]["state"] = "prepared"  # crash before finalize
        Path(self.server.JOB_LEDGER).write_text(json.dumps(ledger))
        code, payload = self.editor_save(
            applied_revision, '{"scenes": [{"caption": "편집기 수정"}]}')
        self.assertEqual(code, 200)
        # The editor save finalized the prepared entry before writing.
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        self.assertEqual(ledger["job-1"]["state"], "applied")
        # Resending the job returns the recorded revision, no re-edit,
        # even though the manuscript is now at a newer revision.
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (200, "applied"))
        self.assertEqual(payload["revision"], applied_revision)
        self.assertEqual(self.updates, 1)

    def test_applied_receipt_returned_after_manuscript_moves_on(self):
        code, payload = self.apply()
        applied_revision = payload["revision"]
        Path(self.path).write_text('{"scenes": [{"caption": "더 새 버전"}]}')
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (200, "applied"))
        self.assertEqual(payload["revision"], applied_revision)
        self.assertEqual(self.updates, 1)

    def test_editor_save_blocked_while_prepared_not_yet_saved(self):
        # Prepared but the manuscript never saved: an editor write would
        # orphan the job, so it is refused until the job is retried.
        applied_text = '{"scenes": [{"caption": "새 자막"}]}'
        Path(self.server.JOB_LEDGER).write_text(json.dumps({"job-1": {
            "job_id": "job-1", "job_digest": "d" * 64, "project": "reel:demo",
            "expected_revision": self.expected,
            "applied_revision": self.agent_edit.revision(applied_text),
            "state": "prepared"}}))
        code, payload = self.editor_save(self.expected, '{"scenes": []}')
        self.assertEqual((code, payload["job_status"]), (409, "prepared"))
        self.assertEqual(Path(self.path).read_text(), '{"scenes": []}')
        # Retrying the job still applies it exactly once.
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (200, "applied"))
        self.assertEqual(Path(self.path).read_text(), applied_text)

    def test_same_job_id_different_digest_conflicts(self):
        self.apply()
        code, payload = self.server.apply_job_revision(
            self.path, self.expected, self.update, "job-1", "e" * 64, "reel:demo")
        self.assertEqual(code, 409)
        self.assertEqual(self.updates, 1)


class SetupScriptOrderTest(unittest.TestCase):
    def test_npm_checked_after_node_selection_and_env_persisted(self):
        root = Path(__file__).resolve().parents[2]
        script = (root / "scripts" / "setup.sh").read_text()
        self.assertLess(script.index("nvm use"), script.index("command -v npm"))
        self.assertIn(".node-env.sh", script)
        self.assertIn('source .node-env.sh', script)
