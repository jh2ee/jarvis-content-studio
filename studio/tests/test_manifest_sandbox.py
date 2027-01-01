"""manifest 샌드박스 UI 연결 검증: 편집->저장->preview->undo/redo/재열기
->동일 revision export, revision 충돌 fail-closed."""
import copy
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import manifest_sandbox  # noqa: E402
from manifest_sandbox import ManifestSandbox, SandboxError  # noqa: E402


class ManifestSandboxTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.sb = ManifestSandbox(root=pathlib.Path(self.tmp.name) / "sb")

    def tearDown(self):
        self.tmp.cleanup()

    def edited_doc(self, word):
        doc = copy.deepcopy(self.sb.current()["manifest"])
        doc["captions"][0]["words"][0]["text"] = word
        doc["captions"][0]["text"] = " ".join(
            w["text"] for w in doc["captions"][0]["words"])
        return doc

    def assert_conflict_unchanged(self, fn, revision):
        """409로 거부되고 current revision/해시가 그대로인지 확인한다."""
        before = self.sb.current()
        self.assertEqual(before["revision"], revision)
        with self.assertRaises(SandboxError) as ctx:
            fn()
        self.assertEqual(ctx.exception.status, 409)
        after = self.sb.current()
        self.assertEqual(after["revision"], revision)
        self.assertEqual(after["manifest_sha256"],
                         before["manifest_sha256"])

    def test_edit_save_preview_undo_reopen_export_same_revision(self):
        cur = self.sb.current()
        seed_rev = cur["revision"]
        doc = copy.deepcopy(cur["manifest"])
        doc["captions"][0]["words"][0]["text"] = "샌드박스"
        doc["captions"][0]["words"][1]["text"] = "편집"
        doc["captions"][0]["words"][2]["text"] = "자막"
        doc["captions"][0]["text"] = "샌드박스 편집 자막"
        saved = self.sb.save(doc, seed_rev)
        self.assertNotEqual(saved["revision"], seed_rev)
        self.assertEqual(saved["parent_id"], seed_rev)

        preview = self.sb.preview(saved["revision"])
        self.assertEqual(preview["revision"], saved["revision"])
        self.assertEqual(preview["manifest_sha256"], saved["manifest_sha256"])
        self.assertEqual(preview["preview_path"],
                         f"{saved['revision']}/index.html")
        preview_index = self.sb.preview_dir / saved["revision"] / "index.html"
        self.assertTrue(preview_index.is_file())
        preview_html = preview_index.read_text()
        for word in ("샌드박스", "편집", "자막"):
            self.assertIn(f">{word}</div>", preview_html)

        # stale revision preview/export는 fail-closed
        with self.assertRaises(SandboxError):
            self.sb.export(seed_rev)
        # stale base로 저장도 거부
        with self.assertRaises(SandboxError):
            self.sb.save(doc, seed_rev)

        # stale 탭 undo는 base_revision 불일치로 거부
        with self.assertRaises(SandboxError):
            self.sb.undo(seed_rev)
        undone = self.sb.undo(saved["revision"])
        self.assertEqual(undone["revision"], seed_rev)

        # 재열기: 새 인스턴스가 같은 current를 읽는다
        reopened = ManifestSandbox(root=self.sb.root).current()
        self.assertEqual(reopened["revision"], seed_rev)
        self.assertEqual(reopened["manifest"]["captions"][0]["text"],
                         cur["manifest"]["captions"][0]["text"])

        exported = self.sb.export(seed_rev)
        self.assertEqual(exported["revision"], seed_rev)
        record = json.loads((self.sb.export_dir / "export.json").read_text())
        self.assertEqual(record["revision"], seed_rev)
        self.assertEqual(record["manifest_sha256"],
                         hashlib.sha256(self.sb.current_path.read_bytes()).hexdigest())
        self.assertEqual(record["index_html_sha256"],
                         hashlib.sha256((self.sb.export_dir / "index.html")
                                        .read_bytes()).hexdigest())
        self.assertEqual(record["publish"], "not-approved")

    def test_preview_immutable_per_revision(self):
        cur = self.sb.current()
        seed_rev = cur["revision"]
        first = self.sb.preview(seed_rev)
        first_index = self.sb.preview_dir / seed_rev / "index.html"
        first_bytes = first_index.read_bytes()
        doc = copy.deepcopy(cur["manifest"])
        doc["captions"][0]["words"][0]["text"] = "변경"
        doc["captions"][0]["text"] = " ".join(
            w["text"] for w in doc["captions"][0]["words"])
        saved = self.sb.save(doc, seed_rev)
        second = self.sb.preview(saved["revision"])
        self.assertNotEqual(first["preview_path"], second["preview_path"])
        # 이전 revision preview URL 대상 파일은 그대로다
        self.assertEqual(first_index.read_bytes(), first_bytes)
        again = self.sb.preview(seed_rev)
        self.assertTrue(again["cached"])
        self.assertEqual(again["index_html_sha256"],
                         first["index_html_sha256"])
        # 해시가 기록과 다르면 fail-closed (생성 경로와 제공 경로 모두)
        self.assertEqual(self.sb.verify_preview(seed_rev), first_index)
        first_index.write_bytes(first_bytes + b"tamper")
        with self.assertRaises(SandboxError):
            self.sb.preview(seed_rev)
        with self.assertRaises(SandboxError):
            self.sb.verify_preview(seed_rev)
        # preview 기록이 없는 revision은 제공하지 않는다
        with self.assertRaises(SandboxError):
            self.sb.verify_preview("rev-never-built")

    def test_editor_html_has_no_inner_html(self):
        html = (pathlib.Path(__file__).resolve().parent.parent
                / "manifest.html").read_text()
        self.assertNotIn("innerHTML", html)
        self.assertIn("base_revision:revision", html)
        self.assertIn("/api/manifest/sandbox/redo", html)

    def test_editor_html_timeline_playback_preview(self):
        html = (pathlib.Path(__file__).resolve().parent.parent
                / "manifest.html").read_text()
        # 재생 컨트롤: 재생/일시정지, 처음부터, 탐색 슬라이더, 시간 표시
        for marker in ('id="play-toggle"', 'id="restart"', 'id="seek"',
                       'id="player-time"', 'id="player-status"'):
            self.assertIn(marker, html)
        # composition 런타임 구동: GSAP 타임라인 seek, clip 구간 표시,
        # video/audio currentTime 동기화, rAF 재생 루프
        self.assertIn("win.__timelines.main", html)
        self.assertIn("player.timeline.seek(t)", html)
        self.assertIn("el.dataset.start", html)
        self.assertIn("el.dataset.duration", html)
        self.assertIn("el.dataset.mediaStart", html)
        self.assertIn("c.media.currentTime=desired", html)
        self.assertIn("requestAnimationFrame(tick)", html)
        # stale preview 재생 차단: preview revision이 현재 revision과
        # 같을 때만 재생하고, revision이 바뀌면 플레이어를 무효화한다
        self.assertIn("previewRevision!==revision", html)
        self.assertIn("invalidatePlayerIfRevisionChanged()", html)
        self.assertIn("j.revision!==requestedRevision", html)
        # 다른 탭이 새 revision을 저장한 경우: 로컬 비교만으로는 부족하므로
        # 재생 전·재생 중·처음부터·탐색 종료 시 서버 revision을 직접
        # 확인하고, 다르면 preview를 무효화한다(fail-closed)
        self.assertIn("verifyServerRevisionBeforePlay", html)
        self.assertIn("await api('/api/manifest/sandbox')", html)
        self.assertIn("j.revision!==previewRevision", html)
        self.assertIn("다른 탭/서버에서 새 revision", html)
        self.assertIn("clearPreviewFrame()", html)
        self.assertIn("player.lastServerCheckAt", html)
        # +dB 프리뷰 clamp는 export와 다름을 화면에 명시한다
        self.assertIn('id="player-volume-note"', html)
        self.assertIn("+dB gain은 프리뷰에서 1.0으로 clamp", html)
        self.assertIn("최종 export 렌더와 다릅니다", html)

    def test_redo_chain_and_invalidation_on_new_save(self):
        seed_rev = self.sb.current()["revision"]
        # undo한 적 없으면 redo 없음
        self.assertFalse(self.sb.current()["can_redo"])
        self.assert_conflict_unchanged(
            lambda: self.sb.redo(seed_rev), seed_rev)

        rev1 = self.sb.save(self.edited_doc("첫째"), seed_rev)["revision"]
        rev2 = self.sb.save(self.edited_doc("둘째"), rev1)["revision"]
        # 저장 직후에는 redo 대상이 없다
        self.assert_conflict_unchanged(lambda: self.sb.redo(rev2), rev2)

        self.assertEqual(self.sb.undo(rev2)["revision"], rev1)
        cur = self.sb.current()
        self.assertTrue(cur["can_redo"])
        self.assertEqual(cur["redo_revision"], rev2)
        self.assertEqual(self.sb.undo(rev1)["revision"], seed_rev)
        # 두 단계 undo 뒤 redo를 두 번 밟아 원래 revision으로 복귀
        self.assertEqual(self.sb.redo(seed_rev)["revision"], rev1)
        redone = self.sb.redo(rev1)
        self.assertEqual(redone["revision"], rev2)
        self.assertFalse(redone["can_redo"])
        self.assert_conflict_unchanged(lambda: self.sb.redo(rev2), rev2)

        # undo 뒤 새 저장이 생기면 옛 가지 redo는 무효화된다
        self.assertEqual(self.sb.undo(rev2)["revision"], rev1)
        rev3 = self.sb.save(self.edited_doc("셋째"), rev1)["revision"]
        self.assertNotEqual(rev3, rev2)
        cur = self.sb.current()
        self.assertFalse(cur["can_redo"])
        self.assertIsNone(cur["redo_revision"])
        self.assert_conflict_unchanged(lambda: self.sb.redo(rev3), rev3)

    def test_revision_conflicts_fail_closed_without_changing_current(self):
        seed_rev = self.sb.current()["revision"]
        rev1 = self.sb.save(self.edited_doc("충돌"), seed_rev)["revision"]
        # stale base 저장 / stale revision preview(미생성)·export /
        # stale 탭 undo·redo는 전부 409이고 current는 그대로다
        self.assert_conflict_unchanged(
            lambda: self.sb.save(self.edited_doc("덮기"), seed_rev), rev1)
        self.assert_conflict_unchanged(
            lambda: self.sb.preview(seed_rev), rev1)
        self.assert_conflict_unchanged(
            lambda: self.sb.export(seed_rev), rev1)
        self.assert_conflict_unchanged(
            lambda: self.sb.undo(seed_rev), rev1)
        self.assert_conflict_unchanged(
            lambda: self.sb.redo(seed_rev), rev1)
        # base_revision 누락(None)도 충돌로 거부한다
        self.assert_conflict_unchanged(lambda: self.sb.undo(None), rev1)
        self.assert_conflict_unchanged(lambda: self.sb.redo(None), rev1)
        self.assert_conflict_unchanged(
            lambda: self.sb.save(self.edited_doc("누락"), None), rev1)

        # 정상 undo 뒤 stale base redo는 거부되고, 맞는 base redo는 된다
        self.assertEqual(self.sb.undo(rev1)["revision"], seed_rev)
        self.assert_conflict_unchanged(
            lambda: self.sb.redo(rev1), seed_rev)
        self.assertEqual(self.sb.redo(seed_rev)["revision"], rev1)

    def test_tampered_redo_stack_rejected(self):
        seed_rev = self.sb.current()["revision"]
        rev1 = self.sb.save(self.edited_doc("변조"), seed_rev)["revision"]
        # parent가 현재 revision과 다른 대상을 스택에 넣으면 redo 거부
        self.sb.redo_path.write_text(json.dumps([seed_rev]))
        self.assertFalse(self.sb.current()["can_redo"])
        self.assert_conflict_unchanged(lambda: self.sb.redo(rev1), rev1)
        # 없는 revision을 가리키는 스택도 거부
        self.sb.redo_path.write_text(json.dumps(["rev-ui-9999"]))
        self.assert_conflict_unchanged(lambda: self.sb.redo(rev1), rev1)
        # 형식이 깨진 스택은 빈 스택으로 취급하지 않는다(500)
        self.sb.redo_path.write_text("{broken")
        with self.assertRaises(SandboxError) as ctx:
            self.sb.redo(rev1)
        self.assertEqual(ctx.exception.status, 500)
        with self.assertRaises(SandboxError) as ctx:
            self.sb.save(self.edited_doc("저장"), rev1)
        self.assertEqual(ctx.exception.status, 500)
        self.sb.redo_path.unlink()
        self.assertEqual(self.sb.current()["revision"], rev1)

    def test_publish_approved_save_rejected(self):
        cur = self.sb.current()
        doc = copy.deepcopy(cur["manifest"])
        doc["approvals"]["publish"] = "approved"
        with self.assertRaises(SandboxError):
            self.sb.save(doc, cur["revision"])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "ffmpeg/ffprobe 필요")
    def test_final_export_same_revision_and_failure_preserves_last_good(self):
        # 실제 CLI 렌더 대신 manifest 캔버스/길이와 같은 MP4를 만드는
        # renderer seam으로 원본 렌더를 대체한다. probe·loudnorm·설치는
        # 실제 ffmpeg 경로를 그대로 탄다.
        template = pathlib.Path(self.tmp.name) / "raw-template.mp4"
        subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y",
             "-f", "lavfi", "-i",
             "color=c=blue:s=1080x1920:r=30:d=18",
             "-f", "lavfi", "-i", "sine=frequency=440:duration=18",
             "-af", "volume=0.1", "-c:v", "libx264", "-preset", "ultrafast",
             "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
             str(template)], check=True, timeout=300)

        def good_renderer(composition_dir, raw_path):
            self.assertTrue((composition_dir / "index.html").is_file())
            shutil.copyfile(template, raw_path)

        seed_rev = self.sb.current()["revision"]
        sb = ManifestSandbox(root=self.sb.root, renderer=good_renderer)
        result = sb.final_export(seed_rev)
        self.assertEqual(result["revision"], seed_rev)
        self.assertEqual(result["publish"], "not-approved")
        self.assertEqual(result["raw_probe"]["width"], 1080)
        self.assertEqual(result["raw_probe"]["height"], 1920)
        # 최종본은 revision+SHA 불변 이름으로 설치되고 고정 final.mp4는 없다
        self.assertEqual(
            result["final_file"],
            f"final-{seed_rev}-{result['final_sha256'][:12]}.mp4")
        self.assertFalse(sb.final_path.exists())
        final_path = sb.final_dir / result["final_file"]
        final_bytes = final_path.read_bytes()
        self.assertTrue(final_bytes)
        self.assertEqual(
            hashlib.sha256(final_bytes).hexdigest(),
            result["final_sha256"])
        sidecar_path = sb.final_dir / (result["final_file"]
                                       + ".loudness.json")
        sidecar = json.loads(sidecar_path.read_text())
        self.assertEqual(sidecar["manifest_revision"], seed_rev)
        self.assertEqual(sidecar["manifest_sha256"],
                         result["manifest_sha256"])
        self.assertEqual(sidecar["index_html_sha256"],
                         result["index_html_sha256"])
        self.assertEqual(sidecar["raw_sha256"], result["raw_sha256"])
        self.assertEqual(sidecar["final_sha256"], result["final_sha256"])
        measured = sidecar["final_measured"]
        self.assertLessEqual(abs(measured["input_i"] - (-14.0)), 0.5)
        self.assertLessEqual(measured["input_tp"], -1.0)
        # 렌더 로그가 revision+raw SHA와 함께 보존된다
        render_log = json.loads(
            (sb.final_dir / result["render_log_file"]).read_text())
        self.assertEqual(render_log["revision"], seed_rev)
        self.assertEqual(render_log["raw_sha256"], result["raw_sha256"])
        self.assertEqual(
            hashlib.sha256(
                (sb.final_dir / result["render_log_file"]).read_bytes()
            ).hexdigest(),
            result["render_log_sha256"])
        # 로그 이름에 내용 해시가 박히고 sidecar에 정확히 연결된다
        self.assertTrue(result["render_log_file"].endswith(
            f"-{result['render_log_sha256'][:12]}.json"))
        self.assertEqual(sidecar["render_log_file"],
                         result["render_log_file"])
        self.assertEqual(sidecar["render_log_sha256"],
                         result["render_log_sha256"])
        render_log_bytes = (
            sb.final_dir / result["render_log_file"]).read_bytes()
        # 제공 경로는 sidecar 해시와 일치할 때만 연다
        self.assertEqual(sb.verify_final_file(result["final_file"]),
                         final_path)
        self.assertEqual(sb.verify_final_file(result["raw_file"]),
                         sb.final_dir / result["raw_file"])
        with self.assertRaises(SandboxError) as ctx:
            sb.verify_final_file("final.mp4")
        self.assertEqual(ctx.exception.status, 404)
        # 현재 revision 최종본 정보가 current()에 실린다
        cur_final = self.sb.current()["final"]
        self.assertEqual(cur_final["revision"], seed_rev)
        self.assertEqual(cur_final["final_file"], result["final_file"])
        with self.assertRaises(SandboxError):
            sb.verify_final_file("../current.json")
        sidecar_bytes = sidecar_path.read_bytes()

        def assert_last_good_preserved():
            self.assertEqual(final_path.read_bytes(), final_bytes)
            self.assertEqual(sidecar_path.read_bytes(), sidecar_bytes)

        # 렌더 실패: 마지막 정상본 보존
        def failing_renderer(composition_dir, raw_path):
            raise RuntimeError("render boom")
        sb_fail = ManifestSandbox(root=self.sb.root,
                                  renderer=failing_renderer)
        with self.assertRaises(SandboxError):
            sb_fail.final_export(seed_rev)
        assert_last_good_preserved()

        # 깨진 원본(probe 실패): 마지막 정상본 보존
        def garbage_renderer(composition_dir, raw_path):
            pathlib.Path(raw_path).write_bytes(b"not an mp4")
        sb_garbage = ManifestSandbox(root=self.sb.root,
                                     renderer=garbage_renderer)
        with self.assertRaises(SandboxError):
            sb_garbage.final_export(seed_rev)
        assert_last_good_preserved()

        # stale revision 최종 export는 409이고 마지막 정상본 보존
        rev1 = self.sb.save(self.edited_doc("최종"), seed_rev)["revision"]
        with self.assertRaises(SandboxError) as ctx:
            sb.final_export(seed_rev)
        self.assertEqual(ctx.exception.status, 409)
        assert_last_good_preserved()
        self.assertEqual(self.sb.current()["revision"], rev1)
        # 새 revision 저장 뒤 기존 final/raw URL은 409로 막히고,
        # current()는 링크용 파일명 없이 마지막 정상본만 알린다
        for name in (result["final_file"], result["raw_file"]):
            with self.assertRaises(SandboxError) as ctx:
                sb.verify_final_file(name)
            self.assertEqual(ctx.exception.status, 409)
        cur = self.sb.current()
        self.assertIsNone(cur["final"])
        self.assertEqual(cur["last_good_final"]["revision"], seed_rev)
        self.assertNotIn("final_file", cur["last_good_final"])
        # undo로 돌아오면 같은 불변 파일이 다시 제공된다
        self.assertEqual(self.sb.undo(rev1)["revision"], seed_rev)
        self.assertEqual(sb.verify_final_file(result["final_file"]),
                         final_path)
        # 동일 revision+raw 재export는 이전 render-log를 덮어쓰지
        # 않고, 반환 로그는 sidecar에 연결된 로그와 같다
        again = sb.final_export(seed_rev)
        self.assertEqual(again["render_log_file"],
                         result["render_log_file"])
        self.assertEqual(again["render_log_sha256"],
                         result["render_log_sha256"])
        self.assertEqual(
            (sb.final_dir / result["render_log_file"]).read_bytes(),
            render_log_bytes)
        assert_last_good_preserved()

        # sidecar 설치 실패(OSError 주입) 시 orphan final이 남지
        # 않고, 동일 revision/raw 재시도가 잔여물 없이 성공한다
        rev2 = self.sb.save(self.edited_doc("복구"), seed_rev)["revision"]
        original_write = manifest_sandbox._atomic_write_json

        def failing_sidecar_write(path, data):
            if path.name.startswith(f"final-{rev2}-") and \
                    path.name.endswith(".mp4.loudness.json"):
                raise OSError("injected sidecar failure")
            return original_write(path, data)

        manifest_sandbox._atomic_write_json = failing_sidecar_write
        try:
            with self.assertRaises(SandboxError) as ctx:
                sb.final_export(rev2)
            self.assertEqual(ctx.exception.status, 500)
        finally:
            manifest_sandbox._atomic_write_json = original_write
        self.assertEqual(
            list(sb.final_dir.glob(f"final-{rev2}-*.mp4")), [])
        self.assertEqual(
            list(sb.final_dir.glob(f"final-{rev2}-*.loudness.json")),
            [])
        assert_last_good_preserved()
        retried = sb.final_export(rev2)
        self.assertEqual(retried["revision"], rev2)
        retried_sidecar = json.loads(
            (sb.final_dir / (retried["final_file"]
                             + ".loudness.json")).read_text())
        self.assertEqual(retried_sidecar["render_log_file"],
                         retried["render_log_file"])
        self.assertEqual(retried_sidecar["render_log_sha256"],
                         retried["render_log_sha256"])
        self.assertEqual(
            hashlib.sha256(
                (sb.final_dir
                 / retried["render_log_file"]).read_bytes()
            ).hexdigest(),
            retried["render_log_sha256"])
        self.assertEqual(sb.verify_final_file(retried["final_file"]),
                         sb.final_dir / retried["final_file"])
        assert_last_good_preserved()

    def test_render_env_tmpdir_and_browser_detection(self):
        home = pathlib.Path(self.tmp.name) / "home"
        chrome = (home / ".cache" / "puppeteer" / "chrome-headless-shell"
                  / "linux-1" / "chrome-headless-shell-linux64"
                  / "chrome-headless-shell")
        chrome.parent.mkdir(parents=True)
        chrome.write_text("#!/bin/sh\n")
        chrome.chmod(0o755)
        saved = os.environ.pop("HYPERFRAMES_BROWSER_PATH", None)
        try:
            env = self.sb._render_env(home=home)
        finally:
            if saved is not None:
                os.environ["HYPERFRAMES_BROWSER_PATH"] = saved
        self.assertEqual(env["TMPDIR"], str(self.sb.root / "render-tmp"))
        self.assertEqual(env["HYPERFRAMES_BROWSER_PATH"], str(chrome))

    def test_render_raw_preserves_cli_success_stdout(self):
        # 실제 CLI 성공 stdout을 버리지 않고 로그로 반환한다
        calls = []

        def fake_run(cmd, capture_output, text, timeout, env):
            calls.append(cmd)
            return subprocess.CompletedProcess(
                cmd, 0, stdout="render ok 540 frames\n", stderr="warn\n")

        original = manifest_sandbox.subprocess.run
        manifest_sandbox.subprocess.run = fake_run
        try:
            log = self.sb._render_raw(
                pathlib.Path(self.tmp.name),
                pathlib.Path(self.tmp.name) / "raw.mp4")
        finally:
            manifest_sandbox.subprocess.run = original
        self.assertEqual(log["returncode"], 0)
        self.assertEqual(log["stdout"], "render ok 540 frames\n")
        self.assertEqual(log["stderr"], "warn\n")
        self.assertEqual(log["command"], calls[0])

    def test_editor_html_final_export_ui(self):
        html = (pathlib.Path(__file__).resolve().parent.parent
                / "manifest.html").read_text()
        self.assertIn('id="final-export"', html)
        self.assertIn("/api/manifest/sandbox/final-export", html)
        self.assertIn('id="final-link"', html)
        self.assertIn('id="raw-link"', html)
        self.assertIn("j.revision!==requestedRevision", html)
        self.assertIn("마지막 정상 최종본이 보존", html)
        # stale 최종본 링크 차단: 저장·undo·redo·재열기·다른 탭·지연 응답
        self.assertIn('id="final-status"', html)
        self.assertIn("function hideFinalLinks", html)
        self.assertIn("function showFinalLinks", html)
        self.assertIn("revision!==requestedRevision", html)
        self.assertIn("last_good_final", html)
        self.assertIn("refreshFinalLinksFromServer", html)
        self.assertIn("final_sha256.slice(0,12)", html)
        # 미저장 편집 stale 차단: dirty/edit-generation을 유지해
        # focus/visibility refresh와 export 지연 응답이 서버
        # revision이 같다는 이유로 이전 링크를 복원하지 못한다
        self.assertIn("let dirty=false, editGeneration=0", html)
        self.assertIn("dirty=true;editGeneration++", html)
        self.assertIn(
            "if(dirty||editGeneration!==requestedGeneration)", html)
        self.assertIn(
            "dirty||editGeneration!==requestedGeneration", html)
        self.assertIn("미저장 편집이 있어 최종본 링크를 숨겼습니다",
                      html)


class EditorManifestModeIsolationTest(unittest.TestCase):
    """editor.html 한 페이지 Manifest 모드가 기존 프로젝트와 격리되는지 검증."""

    @classmethod
    def setUpClass(cls):
        cls.html = (pathlib.Path(__file__).resolve().parent.parent
                    / "editor.html").read_text()

    def function_body(self, name):
        start = self.html.index(f"function {name}(")
        end = self.html.index("\n}", start)
        return self.html[start:end]

    def test_legacy_controls_hidden_and_disabled_in_manifest_mode(self):
        for control in ("project", "agentBtn", "save", "saveAs",
                        "validate", "export", "render-link"):
            self.assertIn(f"'{control}'", self.html)
        body = self.function_body("setManifestMode")
        self.assertIn("LEGACY_CONTROLS.forEach", body)
        self.assertIn("if(on){el.hidden=true;el.disabled=true;}", body)
        self.assertIn("document.querySelector('main').hidden=on", body)
        self.assertIn("$('#foot').hidden=on", body)
        self.assertIn("$('#manifestView').hidden=!on", body)

    def test_sandbox_is_visibly_labeled_not_selected_project(self):
        self.assertIn("Manifest 샌드박스 — 선택된 릴스 프로젝트 아님", self.html)
        self.assertIn("별도 샌드박스 revision을 편집합니다", self.html)
        body = self.function_body("setManifestMode")
        self.assertIn("$('#manifestSandboxBadge').hidden=!on", body)
        self.assertIn("Manifest · 타임라인 (샌드박스)", body)

    def test_parent_shortcuts_blocked_in_manifest_mode(self):
        handler = self.html[self.html.index(
            "document.addEventListener('keydown'"):]
        guard = handler.index("if(manifestMode)")
        legacy = handler.index("e.key.toLowerCase()==='z'")
        self.assertLess(guard, legacy)
        self.assertIn("['s','z','y','d']", handler[:legacy])

    def test_leaving_manifest_mode_pauses_iframe_playback(self):
        body = self.function_body("setManifestMode")
        self.assertIn("else pauseManifestPlayback();", body)
        pause = self.function_body("pauseManifestPlayback")
        self.assertIn("w.pausePlayer()", pause)
        self.assertIn("querySelectorAll('video,audio')", pause)
        self.assertIn("nested.contentDocument", pause)

    def test_mode_switch_preserves_legacy_dirty_and_history(self):
        body = self.function_body("setManifestMode")
        for assignment in ("doc=", "history=", "future=", "dirty=",
                           "history.push", "future.push", "setDirty("):
            self.assertNotIn(assignment, body)
        self.assertIn("stopPlay()", body)
        self.assertIn("legacyModeLabel=$('#mode').textContent", body)

    def test_leaving_manifest_mode_restores_original_control_state(self):
        # 원래 숨겨진 render-link·disabled 저장 버튼이 복귀 시 강제로
        # 활성/표시되지 않도록 진입 전 속성을 저장·복원한다.
        body = self.function_body("setManifestMode")
        self.assertIn("legacyControlState[id]={hidden:el.hidden,"
                      "disabled:!!el.disabled}", body)
        self.assertIn("el.hidden=saved?saved.hidden:false", body)
        self.assertIn("el.disabled=saved?saved.disabled:false", body)
        self.assertIn("if(!on)legacyControlState=null", body)
        # 저장 시점은 컨트롤을 숨기기 전이어야 한다.
        self.assertLess(body.index("legacyControlState={}"),
                        body.index("el.hidden=true"))

    def test_manifest_iframe_has_explicit_light_colors(self):
        # 다크 배경 부모 안에서 검은 글씨가 묻히지 않도록 iframe과
        # manifest 문서 양쪽에 배경/글자색을 명시한다.
        self.assertIn("#manifestFrame{flex:1;width:100%;border:0;"
                      "background:#f7f7f5;color:#16161a}", self.html)
        manifest = (pathlib.Path(__file__).resolve().parent.parent
                    / "manifest.html").read_text()
        self.assertIn("background:#f7f7f5;color:#16161a", manifest)
        self.assertIn("textarea{width:100%;height:52px;margin:4px 0 14px;"
                      "background:#fff;color:#16161a}", manifest)

    def test_pending_play_cancelled_when_leaving_manifest_mode(self):
        # 재생 확인 요청 진행 중 모드를 나가면 숨겨진 iframe이 뒤늦게
        # 재생되지 않는다: 부모가 세대 무효화를 호출하고, iframe은
        # 확인 완료 후 세대가 바뀌었으면 재생 시작을 취소한다.
        pause = self.function_body("pauseManifestPlayback")
        self.assertIn("w.suspendManifestPlayback()", pause)
        manifest = (pathlib.Path(__file__).resolve().parent.parent
                    / "manifest.html").read_text()
        self.assertIn("function suspendManifestPlayback(){", manifest)
        self.assertIn("playbackGeneration++;", manifest)
        play = manifest[manifest.index("async function playPlayer()"):]
        self.assertIn("const generation=playbackGeneration;", play)
        self.assertLess(play.index("await verifyServerRevisionBeforePlay()"),
                        play.index("generation!==playbackGeneration"))
        self.assertLess(play.index("generation!==playbackGeneration"),
                        play.index("player.playing=true"))
        restart = manifest[manifest.index("$('restart').addEventListener"):]
        self.assertIn("if(generation!==playbackGeneration)return;", restart)

    def test_manifest_iframe_lazy_loaded_once(self):
        body = self.function_body("setManifestMode")
        self.assertIn("if(on&&!manifestLoaded)", body)
        self.assertIn("$('#manifestFrame').src='/manifest-editor'", body)
        self.assertIn("$('#manifestToggle').onclick", self.html)


if __name__ == "__main__":
    unittest.main()
