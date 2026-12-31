"""manifest 샌드박스 UI 연결 검증: 편집->저장->preview->undo/redo/재열기
->동일 revision export, revision 충돌 fail-closed."""
import copy
import hashlib
import json
import pathlib
import sys
import tempfile
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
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
