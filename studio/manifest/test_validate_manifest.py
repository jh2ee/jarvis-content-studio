#!/usr/bin/env python3
"""Negative tests: each mutation dot flagged must be rejected (schema or semantic)."""
import copy
import json
import pathlib
import unittest

import validate_manifest as vm

HERE = pathlib.Path(__file__).resolve().parent
BASE = json.loads((HERE / "fixture-18s.json").read_text())
SCHEMA = json.loads((HERE / "manifest.schema.json").read_text())


def schema_ok(m):
    import jsonschema
    try:
        jsonschema.validate(m, SCHEMA)
        return True
    except jsonschema.ValidationError:
        return False


class TestManifest(unittest.TestCase):
    def assertRejected(self, m, label):
        self.assertTrue(not schema_ok(m) or vm.validate(m), f"not rejected: {label}")

    def test_fixture_passes(self):
        self.assertTrue(schema_ok(BASE))
        self.assertEqual(vm.validate(BASE), [])

    def test_missing_asset_ref(self):
        m = copy.deepcopy(BASE); m["scenes"][0]["tracks"][0]["asset_id"] = "nope"
        self.assertRejected(m, "missing ref")

    def test_duplicate_asset_id(self):
        m = copy.deepcopy(BASE); m["assets"][1]["id"] = m["assets"][0]["id"]
        self.assertRejected(m, "dup asset")

    def test_scene_reversed(self):
        m = copy.deepcopy(BASE); m["scenes"][0]["timeline_end_ms"] = 0
        self.assertRejected(m, "scene reversed")

    def test_source_reversed(self):
        m = copy.deepcopy(BASE)
        t = m["scenes"][0]["tracks"][0]; t["source_start_ms"], t["source_end_ms"] = 6000, 0
        self.assertRejected(m, "source reversed")

    def test_caption_reversed(self):
        m = copy.deepcopy(BASE); m["captions"][0]["start_ms"], m["captions"][0]["end_ms"] = 6000, 0
        self.assertRejected(m, "caption reversed")

    def test_scene_overlap(self):
        m = copy.deepcopy(BASE); m["scenes"][1]["timeline_start_ms"] = 3000
        self.assertRejected(m, "scene overlap")

    def test_bottom_creator_missing(self):
        m = copy.deepcopy(BASE)
        m["scenes"][0]["tracks"] = [t for t in m["scenes"][0]["tracks"] if t["role"] != "bottom_creator"]
        self.assertRejected(m, "C3 bottom missing")

    def test_voice_ref_is_video(self):
        m = copy.deepcopy(BASE); m["audio"]["voice_asset_id"] = "top-screen"
        self.assertRejected(m, "voice=video")

    def test_publish_approved_rights_unverified(self):
        m = copy.deepcopy(BASE); m["approvals"]["publish"] = "approved"
        self.assertRejected(m, "publish w/ unverified rights")

    def test_wrong_resolution(self):
        m = copy.deepcopy(BASE); m["canvas"]["width"] = 100
        self.assertRejected(m, "resolution")

    def test_wrong_loudness(self):
        m = copy.deepcopy(BASE); m["audio"]["target_lufs"] = -30
        self.assertRejected(m, "loudness")

    def test_lip_sync_allowance_too_loose(self):
        m = copy.deepcopy(BASE); m["qc"]["lip_sync"]["pass_max_ms"] = 500
        self.assertRejected(m, "lip-sync allowance")

    def test_keyframe_out_of_range(self):
        m = copy.deepcopy(BASE)
        m["scenes"][0]["tracks"][0]["keyframes"] = [
            {"at_ms": 99999, "property": "opacity", "value": 0.5, "interpolation": "linear"}]
        self.assertRejected(m, "keyframe range")

    def test_keyframe_arbitrary_property(self):
        m = copy.deepcopy(BASE)
        m["scenes"][0]["tracks"][0]["keyframes"] = [
            {"at_ms": 0, "property": "eval", "value": 1, "interpolation": "hold"}]
        self.assertRejected(m, "keyframe property")

    def test_word_cue_outside_caption(self):
        m = copy.deepcopy(BASE); m["captions"][0]["words"][0]["end_ms"] = 99999
        self.assertRejected(m, "word cue range")

    # --- dot PR #16 independent mutation checks ---
    def test_bottom_creator_other_video(self):
        m = copy.deepcopy(BASE); m["scenes"][0]["tracks"][1]["asset_id"] = "top-screen"
        self.assertRejected(m, "bottom references other video")

    def test_character_identity_mismatch(self):
        m = copy.deepcopy(BASE); m["creator"]["character_id"] = "C9"
        self.assertRejected(m, "character_id not C3")

    def test_voice_identity_mismatch(self):
        m = copy.deepcopy(BASE); m["creator"]["voice_id"] = "C9"
        self.assertRejected(m, "voice_id not C4 / tts mismatch")

    def test_audio_voice_asset_mismatch(self):
        m = copy.deepcopy(BASE)
        other = copy.deepcopy(m["assets"][2]); other["id"] = "other-voice"
        other["origin"] = "fixture://other-voice"; m["assets"].append(other)
        m["audio"]["voice_asset_id"] = "other-voice"
        self.assertRejected(m, "audio voice != creator voice")

    def test_voice_track_other_asset(self):
        m = copy.deepcopy(BASE)
        other = copy.deepcopy(m["assets"][2]); other["id"] = "other-voice"
        other["origin"] = "fixture://other-voice"; m["assets"].append(other)
        m["audio"]["tracks"][0]["asset_id"] = "other-voice"
        self.assertRejected(m, "voice track != creator voice")

    def test_voice_gap(self):
        m = copy.deepcopy(BASE)
        t = m["audio"]["tracks"][0]; t["timeline_end_ms"] = t["source_end_ms"] = 12000
        self.assertRejected(m, "voice gap at end")

    def test_top_bottom_placement_overlap(self):
        m = copy.deepcopy(BASE); m["scenes"][0]["tracks"][1]["placement"]["y"] = 900
        self.assertRejected(m, "top/bottom placement overlap")

    def test_fixture_rights_cleared_publish_approved(self):
        m = copy.deepcopy(BASE)
        for a in m["assets"]:
            a["rights_status"] = "cleared"
        m["approvals"] = {"asset_rights": "approved", "ai_label": "approved", "publish": "approved"}
        self.assertRejected(m, "fixture relabelled rights-cleared + publish approved")

    def _measurement(self, **kw):
        meas = {"clip_id": "c3-lipsync-output", "start_ms": 0, "end_ms": 5000,
                "eval_fps": 25, "offset_frames": 1, "offset_ms": 40,
                "confidence": 0.9, "manual_verdict": "pass", "evidence_timecode": "00:00:01:00"}
        meas.update(kw)
        return meas

    def test_qa_pass_with_large_offset(self):
        m = copy.deepcopy(BASE)
        m["qa_evidence"]["measurements"] = [
            self._measurement(offset_frames=5, offset_ms=200, manual_verdict="pass")]
        self.assertRejected(m, "QA pass at 200ms")

    def test_qa_manual_review_with_large_offset(self):
        m = copy.deepcopy(BASE)
        m["qa_evidence"]["measurements"] = [
            self._measurement(offset_frames=4, offset_ms=160, manual_verdict="manual_review")]
        self.assertRejected(m, "QA manual_review at 160ms")

    def test_qa_offset_frames_ms_mismatch(self):
        m = copy.deepcopy(BASE)
        m["qa_evidence"]["measurements"] = [self._measurement(offset_frames=0, offset_ms=40)]
        self.assertRejected(m, "QA offset frames/ms mismatch")

    def test_qa_duplicate_window_conflicting_verdicts(self):
        m = copy.deepcopy(BASE)
        m["qa_evidence"]["measurements"] = [self._measurement(),
                                            self._measurement(manual_verdict="fail")]
        self.assertRejected(m, "QA duplicate window")

    def test_qa_measurement_missing_clip(self):
        m = copy.deepcopy(BASE)
        m["qa_evidence"]["measurements"] = [self._measurement(clip_id="nope")]
        self.assertRejected(m, "QA clip ref")

    def _real_manifest(self):
        m = copy.deepcopy(BASE)
        for a in m["assets"]:
            a["provenance"] = "ai_generated" if a["kind"] in ("i2v", "audio") else "real_footage"
            a["origin"] = f"assets/{a['id']}.bin"
            a["rights_status"] = "cleared"
        m["approvals"] = {"asset_rights": "approved", "ai_label": "approved", "publish": "approved"}
        return m

    def test_publish_approved_without_qa_evidence(self):
        self.assertRejected(self._real_manifest(), "publish approved, no QA evidence")

    def test_real_manifest_with_passing_qa_passes(self):
        m = self._real_manifest()
        m["qa_evidence"].update({
            "report_path": "qa/report.json", "commands": ["syncnet ..."],
            "tool_versions": {"syncnet": "test"},
            "measurements": [self._measurement()]})
        self.assertTrue(schema_ok(m))
        self.assertEqual(vm.validate(m), [])

    def test_asset_origin_traversal_and_absolute(self):
        for origin in ("../outside.mp4", "/etc/passwd", "https://example.com/a.mp4",
                       "assets/../../outside.mp4", "~/a.mp4"):
            m = self._real_manifest(); m["assets"][0]["origin"] = origin
            self.assertRejected(m, f"unsafe origin {origin}")

    def test_fixture_provenance_origin_mismatch(self):
        m = copy.deepcopy(BASE); m["assets"][0]["origin"] = "assets/top-screen.mp4"
        self.assertRejected(m, "fixture provenance, real origin")
        m = copy.deepcopy(BASE); m["assets"][0]["provenance"] = "real_footage"
        self.assertRejected(m, "real provenance, fixture origin")
        m = copy.deepcopy(BASE); m["assets"][0]["origin"] = "fixture://someone-else"
        self.assertRejected(m, "fixture origin not bound to asset id")

    def test_verify_asset_files_root_escape(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = pathlib.Path(td) / "root"; root.mkdir()
            outside = pathlib.Path(td) / "outside.bin"; outside.write_bytes(b"x")
            (root / "link.bin").symlink_to(outside)
            for origin in ("../outside.bin", str(outside), "link.bin"):
                m = self._real_manifest(); m["assets"] = [m["assets"][0]]
                m["assets"][0]["origin"] = origin
                errors, skipped = vm.verify_asset_files(m, root)
                self.assertTrue(errors, f"root escape not rejected: {origin}")
                self.assertEqual(skipped, [])

    def test_verify_asset_files_fixture_mismatch_not_skipped(self):
        m = copy.deepcopy(BASE); m["assets"][0]["provenance"] = "real_footage"
        errors, skipped = vm.verify_asset_files(m, HERE)
        self.assertTrue(any("top-screen" in e for e in errors))
        self.assertNotIn("top-screen", skipped)

    def test_jsonschema_missing_fails_closed(self):
        import os, subprocess, sys, tempfile
        with tempfile.TemporaryDirectory() as td:
            pathlib.Path(td, "jsonschema.py").write_text("raise ImportError('blocked')\n")
            env = dict(os.environ, PYTHONPATH=td)
            r = subprocess.run([sys.executable, str(HERE / "validate_manifest.py"),
                                str(HERE / "fixture-18s.json")],
                               capture_output=True, text=True, env=env)
            self.assertEqual(r.returncode, 1, r.stdout + r.stderr)
            self.assertIn("FAIL", r.stdout)


if __name__ == "__main__":
    unittest.main()
