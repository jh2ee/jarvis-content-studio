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


if __name__ == "__main__":
    unittest.main()
