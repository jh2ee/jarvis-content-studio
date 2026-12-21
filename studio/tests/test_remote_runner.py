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

    def _checks(self, ffmpeg=True, ffprobe=True, present=True, logged_in=True):
        return {
            "node": {"major_ok": True},
            "ffmpeg": {"ok": ffmpeg},
            "ffprobe": {"ok": ffprobe},
            "codex": {"present": present, "logged_in": logged_in},
        }

    def test_hints_name_ffmpeg_path_and_codex_steps(self):
        # dot PR #11 Mac finding: FFmpeg exists in an existing Conda env
        # but not on the Studio shell PATH; Codex CLI is not installed;
        # setup.sh installs neither. Hints must say each next step.
        hints = doctor.tool_hints(self._checks(
            ffmpeg=False, present=False, logged_in=None))
        joined = "\n".join(hints)
        self.assertIn("setup.sh", joined)
        self.assertIn("command -v ffmpeg ffprobe", joined)
        self.assertIn("Conda", joined)
        self.assertIn("codex login status", joined)

    def test_codex_install_hint_checks_status_before_login(self):
        # dot PR #11 Mac finding: a fresh CLI install picked up the
        # existing login, so the hint must ask for `codex login status`
        # first and only send the user to `codex login` when logged out.
        hint = doctor.CODEX_INSTALL_HINT
        self.assertLess(hint.index("`codex login status`"),
                        hint.index("`codex login`"))
        root = Path(__file__).resolve().parents[2]
        env = (root / "ENVIRONMENT.md").read_text()
        self.assertLess(env.index("codex login status"),
                        env.index("\ncodex login\n"))

    def test_bundled_fonts_match_reel_references_and_sums(self):
        # Phase 0: fresh clones 404'd on every designated font. The
        # files Reel.tsx loads must ship in public/fonts with OFL
        # licenses and SHA-256 sums recorded in FONTS.md.
        import hashlib
        import re
        root = Path(__file__).resolve().parents[2]
        reel = (root / "reels-pipeline" / "src" / "Reel.tsx").read_text()
        refs = re.findall(r"staticFile\('fonts/([^']+)'\)", reel)
        self.assertEqual(len(refs), 4)
        fonts_dir = root / "reels-pipeline" / "public" / "fonts"
        manifest = (fonts_dir / "FONTS.md").read_text()
        for ref in refs:
            path = fonts_dir / ref
            self.assertTrue(path.is_file(), ref)
            self.assertGreater(path.stat().st_size, 10_000, ref)
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            self.assertIn(digest, manifest, ref)
        for license_name in ("LICENSE-Pretendard.txt",
                             "LICENSE-JetBrainsMono.txt"):
            text = (fonts_dir / license_name).read_text()
            self.assertIn("SIL Open Font License", text)

    def test_hints_codex_login_only_and_all_ok(self):
        hints = doctor.tool_hints(self._checks(logged_in=False))
        self.assertEqual(len(hints), 1)
        self.assertIn("codex login", hints[0])
        self.assertEqual(doctor.tool_hints(self._checks()), [])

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

    def _http_error(self, code, payload):
        import io
        from urllib.error import HTTPError
        body = json.dumps(payload).encode("utf-8")
        return HTTPError("http://127.0.0.1", code, "conflict", None,
                         io.BytesIO(body))

    def test_pending_job_409_retries_instead_of_terminal_failure(self):
        # dot PR #11 follow-up: a 409 with pending_job_id (earlier job
        # still prepared) must not terminally fail this job; a plain
        # revision-conflict 409 (previous test) still does.
        class PendingThenOkClient:
            def __init__(self, outer):
                self.calls = 0
                self.outer = outer

            def edit_project(self, kind, name, revision, edits, job_id=None, job_digest=None):
                self.calls += 1
                if self.calls == 1:
                    raise self.outer._http_error(409, {
                        "error": "먼저 접수된 작업이 아직 확정되지 않았습니다.",
                        "job_status": "prepared", "error_code": "pending_job",
                        "retryable": True, "pending_job_id": "job-0"})
                return {"revision": "b" * 64}

            def job_result(self, job_id):
                return {"job_id": job_id, "job_status": "unknown"}

        client = PendingThenOkClient(self)
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=1000.0)
        self.assertEqual(out[0]["status"], "retrying")
        self.assertIn("pending_job_id=job-0", out[0]["last_error"])
        self.assertFalse((self.receipts / "job-1.json").exists())
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=2000.0)
        self.assertEqual(out[0]["status"], "applied")
        self.assertEqual(client.calls, 2)

    def test_revision_conflict_409_body_is_terminal(self):
        class ConflictClient:
            def __init__(self, outer):
                self.calls = 0
                self.outer = outer

            def edit_project(self, kind, name, revision, edits, job_id=None, job_digest=None):
                self.calls += 1
                raise self.outer._http_error(409, {
                    "error": "다른 편집이 먼저 저장됐습니다.",
                    "error_code": "revision_conflict", "retryable": False})

        client = ConflictClient(self)
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=1000.0)
        self.assertEqual(out[0]["status"], "failed")
        self.assertIn("다른 편집", out[0]["error"])
        self.assertEqual(remote_runner.run_once(
            self.inbox, self.receipts, {"reel:demo"}, client, now=2000.0), [])
        self.assertEqual(client.calls, 1)

    def test_cancelled_job_is_never_applied_on_resend(self):
        # Owner cancelled the job in the UI while it was confirmed
        # unapplied; the runner learns it from the ledger and must not
        # apply the resend.
        self.receipts.mkdir()
        (self.receipts / "job-1.attempt.json").write_text(json.dumps({
            "job_id": "job-1", "status": "retrying", "attempts": 1,
            "next_retry_at": 0}))
        class CancelledClient:
            def __init__(self):
                self.calls = 0

            def edit_project(self, kind, name, revision, edits, job_id=None, job_digest=None):
                self.calls += 1
                return {"revision": "b" * 64}

            def job_result(self, job_id):
                return {"job_id": job_id, "job_status": "cancelled"}

        client = CancelledClient()
        out = remote_runner.run_once(self.inbox, self.receipts, {"reel:demo"}, client, now=1000.0)
        self.assertEqual(out[0]["status"], "cancelled")
        self.assertEqual(client.calls, 0)
        self.assertEqual(remote_runner.run_once(
            self.inbox, self.receipts, {"reel:demo"}, client, now=2000.0), [])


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

    def seed_prepared(self):
        applied_text = '{"scenes": [{"caption": "새 자막"}]}'
        Path(self.server.JOB_LEDGER).write_text(json.dumps({"job-1": {
            "job_id": "job-1", "job_digest": "d" * 64, "project": "reel:demo",
            "expected_revision": self.expected,
            "applied_revision": self.agent_edit.revision(applied_text),
            "state": "prepared"}}))
        return applied_text

    def test_cancel_unapplied_prepared_unblocks_save_and_tombstones(self):
        # dot PR #11 follow-up: runner never returns for a prepared but
        # unsaved job; cancelling it (confirmed unapplied) unblocks
        # manual saving, and a later resend must not apply it.
        self.seed_prepared()
        code, payload = self.editor_save(self.expected, '{"scenes": []}')
        self.assertEqual((code, payload["pending_job_id"]), (409, "job-1"))
        self.assertTrue(payload["retryable"])
        self.assertEqual(payload["error_code"], "pending_job")
        code, payload = self.server.cancel_prepared_job("job-1", self.path)
        self.assertEqual((code, payload["job_status"]), (200, "cancelled"))
        # Manual save works again.
        code, payload = self.editor_save(
            self.expected, '{"scenes": [{"caption": "수동 저장"}]}')
        self.assertEqual(code, 200)
        # Resending the cancelled job is rejected, never applied.
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (409, "cancelled"))
        self.assertFalse(payload["retryable"])
        self.assertEqual(self.updates, 0)
        self.assertIn("수동 저장", Path(self.path).read_text())
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        self.assertEqual(ledger["job-1"]["state"], "cancelled")
        # Cancelling again is idempotent.
        code, payload = self.server.cancel_prepared_job("job-1", self.path)
        self.assertEqual((code, payload["job_status"]), (200, "cancelled"))

    def test_cancel_refused_when_job_actually_applied(self):
        code, payload = self.apply()
        applied_revision = payload["revision"]
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        ledger["job-1"]["state"] = "prepared"  # crash before finalize
        Path(self.server.JOB_LEDGER).write_text(json.dumps(ledger))
        code, payload = self.server.cancel_prepared_job("job-1", self.path)
        self.assertEqual((code, payload["job_status"]), (409, "applied"))
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        self.assertEqual(ledger["job-1"]["state"], "applied")
        code, payload = self.apply()  # receipt still recoverable
        self.assertEqual((code, payload["revision"]), (200, applied_revision))
        self.assertEqual(self.updates, 1)

    def test_cancel_refused_when_unapplied_cannot_be_confirmed(self):
        self.seed_prepared()
        Path(self.path).write_text('{"scenes": [{"caption": "다른 버전"}]}')
        code, payload = self.server.cancel_prepared_job("job-1", self.path)
        self.assertEqual((code, payload["job_status"]), (409, "prepared"))
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        self.assertEqual(ledger["job-1"]["state"], "prepared")

    def test_corrupt_ledger_is_503_never_empty_and_untouched(self):
        # dot PR #14: a ledger read/parse failure must not become an
        # empty ledger (that could re-apply a job or overwrite the
        # only receipt). Every path fails retryably and writes nothing.
        for bad in ("{broken", "[]", '{"job-1": 3}'):
            Path(self.server.JOB_LEDGER).write_text(bad)
            code, payload = self.apply()
            self.assertEqual(code, 503, bad)
            self.assertEqual(payload["error_code"], "ledger_unavailable")
            self.assertTrue(payload["retryable"])
            code, payload = self.server.cancel_prepared_job("job-1", self.path)
            self.assertEqual((code, payload["error_code"]),
                             (503, "ledger_unavailable"))
            code, payload = self.editor_save(self.expected, '{"scenes": []}')
            self.assertEqual((code, payload["error_code"]),
                             (503, "ledger_unavailable"))
            self.assertEqual(Path(self.server.JOB_LEDGER).read_text(), bad)
            self.assertEqual(Path(self.path).read_text(), '{"scenes": []}')
        self.assertEqual(self.updates, 0)
        # Recovery: a readable ledger lets the same job apply once.
        Path(self.server.JOB_LEDGER).write_text("{}")
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (200, "applied"))
        self.assertEqual(self.updates, 1)

    def test_final_ledger_write_failure_after_save_recovers(self):
        # dot PR #14 (5cc970e): only the final ledger write fails,
        # after the manuscript save. That is not "manuscript
        # unchanged": the response is a retryable 503 with the job
        # still "prepared" on disk and the manuscript already at the
        # applied revision. Recovery returns that same revision and
        # never re-edits.
        real_write = self.server._ledger_write

        def fail_finalize(data):
            if data.get("job-1", {}).get("state") == "applied":
                raise self.server.LedgerUnavailableError("disk full")
            return real_write(data)

        self.server._ledger_write = fail_finalize
        try:
            code, payload = self.apply()
        finally:
            self.server._ledger_write = real_write
        self.assertEqual(code, 503)
        self.assertEqual(payload["error_code"], "ledger_unavailable")
        self.assertTrue(payload["retryable"])
        self.assertEqual(payload["job_status"], "prepared")
        applied_text = '{"scenes": [{"caption": "새 자막"}]}'
        applied_revision = self.agent_edit.revision(applied_text)
        self.assertEqual(payload["applied_revision"], applied_revision)
        # Manuscript did change; on-disk ledger is still prepared.
        self.assertEqual(Path(self.path).read_text(), applied_text)
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        self.assertEqual(ledger["job-1"]["state"], "prepared")
        self.assertEqual(self.updates, 1)
        # Recovery: resend finalizes and returns the same revision.
        code, payload = self.apply()
        self.assertEqual((code, payload["job_status"]), (200, "applied"))
        self.assertTrue(payload["recovered"])
        self.assertEqual(payload["revision"], applied_revision)
        self.assertEqual(self.updates, 1)  # no re-edit
        ledger = json.loads(Path(self.server.JOB_LEDGER).read_text())
        self.assertEqual(ledger["job-1"]["state"], "applied")

    def test_unreadable_ledger_path_is_503_not_empty(self):
        Path(self.server.JOB_LEDGER).mkdir()
        code, payload = self.apply()
        self.assertEqual((code, payload["error_code"]),
                         (503, "ledger_unavailable"))
        self.assertEqual(self.updates, 0)

    def test_revision_conflict_409_is_not_retryable(self):
        code, payload = self.editor_save("f" * 64, '{"scenes": []}')
        self.assertEqual(code, 409)
        self.assertEqual(payload["error_code"], "revision_conflict")
        self.assertFalse(payload["retryable"])
        self.assertNotIn("pending_job_id", payload)


class SetupScriptOrderTest(unittest.TestCase):
    def test_npm_checked_after_node_selection_and_env_persisted(self):
        root = Path(__file__).resolve().parents[2]
        script = (root / "scripts" / "setup.sh").read_text()
        self.assertLess(script.index("nvm use"), script.index("command -v npm"))
        self.assertIn(".node-env.sh", script)
        self.assertIn('source .node-env.sh', script)
