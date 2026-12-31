"""manifest 샌드박스 UI 연결 검증: 편집->저장->preview->undo/재열기->동일 revision export."""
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

    def test_publish_approved_save_rejected(self):
        cur = self.sb.current()
        doc = copy.deepcopy(cur["manifest"])
        doc["approvals"]["publish"] = "approved"
        with self.assertRaises(SandboxError):
            self.sb.save(doc, cur["revision"])


if __name__ == "__main__":
    unittest.main()
