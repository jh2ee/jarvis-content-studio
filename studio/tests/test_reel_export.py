import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from studio import reel_export

class ReelExportTest(unittest.TestCase):
    def test_rejected_edit_does_not_start_render_or_touch_last_good(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "out").mkdir()
            final = base / "out" / "draft-final.mp4"
            final.write_bytes(b"last-good")
            with patch.object(reel_export, "execute",
                              side_effect=reel_export.ExportError("bad source")) as execute:
                with self.assertRaises(reel_export.ExportError):
                    reel_export.prepare(base, "draft", b'{"scenes":[]}')
                self.assertEqual(execute.call_count, 1)
            self.assertEqual(final.read_bytes(), b"last-good")

    def test_export_uses_one_snapshot_and_failure_preserves_previous_file(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            (base / "out").mkdir()
            final = base / "out" / "draft-final.mp4"
            final.write_bytes(b"last-good")
            used = []
            def run(args, cwd, timeout):
                if "scripts/validate.py" in args:
                    used.append(json.loads(Path(args[-1]).read_text()))
                elif args[0].endswith("remotion"):
                    path = next(a.split("=", 1)[1] for a in args if a.startswith("--props="))
                    used.append(json.loads(Path(path).read_text()))
                    Path(args[4]).write_bytes(b"raw")
                elif "scripts/finish_audio.py" in args:
                    raise reel_export.ExportError("audio gate")
                return "ok"
            src = b'{"title":"saved revision","scenes":[{"type":"hook"}]}'
            with patch.object(reel_export, "execute", side_effect=run):
                with reel_export.prepare(base, "draft", src) as snapshot:
                    with self.assertRaises(reel_export.ExportError):
                        snapshot.render()
            self.assertEqual(used, [json.loads(src), json.loads(src)])
            self.assertEqual(final.read_bytes(), b"last-good")
            self.assertEqual(len(list((base / "out").iterdir())), 1)

    def test_promotes_only_normalized_output(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            def run(args, cwd, timeout):
                if "scripts/finish_audio.py" in args:
                    Path(args[-1]).write_bytes(b"normalized")
                return "ok"
            with patch.object(reel_export, "execute", side_effect=run):
                with reel_export.prepare(base, "fresh", b'{}') as snapshot:
                    snapshot.render()
            self.assertEqual((base / "out/fresh-final.mp4").read_bytes(), b"normalized")
