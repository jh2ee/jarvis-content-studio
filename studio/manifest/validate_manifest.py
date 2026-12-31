#!/usr/bin/env python3
"""Semantic validator for the reels-platform project manifest.

JSON Schema (manifest.schema.json) checks shape and hard bounds; this module
checks the cross-field conditions schema cannot express: references, duplicate
IDs, time ordering/overlap, two-split track composition, rights fail-closed,
keyframe range, placement inside canvas, and frame alignment.
Fixture assets (provenance="fixture", fixture:// origins, synthetic hashes)
validate structure only and are NOT render-verified; real assets must pass
verify_asset_files() against actual bytes before any render/publish gate.
"""
import hashlib
import json
import pathlib
import sys

VISUAL_KINDS = {"video", "image", "hyperframes", "t2v", "i2v"}
KEYFRAME_PROPERTIES = {"opacity", "scale", "x", "y", "rotation_deg"}


def _dupes(ids, label, errors):
    seen = set()
    for i in ids:
        if i in seen:
            errors.append(f"duplicate {label} id: {i}")
        seen.add(i)


def validate(m):
    errors = []
    assets = {a["id"]: a for a in m.get("assets", [])}
    _dupes([a["id"] for a in m.get("assets", [])], "asset", errors)
    _dupes([s["id"] for s in m.get("scenes", [])], "scene", errors)
    _dupes([c["id"] for c in m.get("captions", [])], "caption", errors)
    _dupes([t["id"] for s in m.get("scenes", []) for t in s.get("tracks", [])], "track", errors)
    _dupes([t["id"] for t in m.get("audio", {}).get("tracks", [])], "audio track", errors)

    fps = m["canvas"]["fps"]["numerator"] / m["canvas"]["fps"]["denominator"]
    W, H = m["canvas"]["width"], m["canvas"]["height"]

    def frame_aligned(ms, label):
        frames = ms * fps / 1000.0
        if abs(frames - round(frames)) > 1e-6:
            errors.append(f"{label} {ms}ms is not frame-aligned at {fps}fps")

    def check_ref(asset_id, kinds, label):
        a = assets.get(asset_id)
        if a is None:
            errors.append(f"{label} references missing asset: {asset_id}")
            return None
        if kinds and a["kind"] not in kinds:
            errors.append(f"{label} asset {asset_id} kind {a['kind']} not in {sorted(kinds)}")
        return a

    def check_span(start, end, label):
        if end <= start:
            errors.append(f"{label} end<=start ({start}..{end})")
            return False
        return True

    # scenes: ordered, non-overlapping, contiguous from 0
    prev_end = 0
    for s in m.get("scenes", []):
        check_span(s["timeline_start_ms"], s["timeline_end_ms"], f"scene {s['id']}")
        if s["timeline_start_ms"] < prev_end:
            errors.append(f"scene {s['id']} overlaps previous scene")
        if s["timeline_start_ms"] != prev_end:
            errors.append(f"scene {s['id']} not contiguous (starts {s['timeline_start_ms']}, expected {prev_end})")
        prev_end = max(prev_end, s["timeline_end_ms"])
        frame_aligned(s["timeline_start_ms"], f"scene {s['id']} start")
        frame_aligned(s["timeline_end_ms"], f"scene {s['id']} end")
        scene_dur = s["timeline_end_ms"] - s["timeline_start_ms"]

        roles = [t["role"] for t in s.get("tracks", [])]
        if m["project"]["format"] == "two_split_creator":
            if roles.count("top") != 1 or roles.count("bottom_creator") != 1:
                errors.append(f"scene {s['id']} two-split requires exactly one top + one bottom_creator track, got {roles}")
        for t in s.get("tracks", []):
            a = check_ref(t["asset_id"], VISUAL_KINDS, f"track {t['id']}")
            check_span(t["source_start_ms"], t["source_end_ms"], f"track {t['id']} source")
            # 1:1 source->timeline mapping in v0.1; speed ramps need a schema revision
            if t["source_end_ms"] - t["source_start_ms"] != scene_dur:
                errors.append(f"track {t['id']} source duration != scene duration")
            if a and a.get("duration_ms") is not None and t["source_end_ms"] > a["duration_ms"]:
                errors.append(f"track {t['id']} source exceeds asset duration {a['duration_ms']}ms")
            p = t["placement"]
            if p["x"] + p["width"] > W or p["y"] + p["height"] > H or p["width"] <= 0 or p["height"] <= 0:
                errors.append(f"track {t['id']} placement outside canvas")
            last_at = -1
            for k in t.get("keyframes", []):
                if k["property"] not in KEYFRAME_PROPERTIES:
                    errors.append(f"track {t['id']} keyframe property not allowed: {k['property']}")
                if not (0 <= k["at_ms"] <= scene_dur):
                    errors.append(f"track {t['id']} keyframe at_ms {k['at_ms']} outside scene 0..{scene_dur}")
                if k["at_ms"] < last_at:
                    errors.append(f"track {t['id']} keyframes not sorted")
                last_at = k["at_ms"]
    total_ms = prev_end

    # captions + word cues
    prev_c_end = 0
    for c in m.get("captions", []):
        check_span(c["start_ms"], c["end_ms"], f"caption {c['id']}")
        if c["start_ms"] < prev_c_end:
            errors.append(f"caption {c['id']} overlaps previous caption")
        if c["end_ms"] > total_ms:
            errors.append(f"caption {c['id']} ends after timeline {total_ms}ms")
        prev_c_end = max(prev_c_end, c["end_ms"])
        w_prev = c["start_ms"]
        for w in c.get("words", []):
            check_span(w["start_ms"], w["end_ms"], f"caption {c['id']} word '{w['text']}'")
            if w["start_ms"] < w_prev or w["end_ms"] > c["end_ms"]:
                errors.append(f"caption {c['id']} word '{w['text']}' outside caption span/order")
            w_prev = max(w_prev, w["end_ms"])

    # creator identity refs
    cr = m.get("creator", {})
    check_ref(cr.get("presenter_asset_id"), {"i2v", "t2v", "video"}, "creator presenter")
    check_ref(cr.get("voice_asset_id"), {"audio"}, "creator voice")
    if cr.get("lip_sync_output_asset_id"):
        check_ref(cr["lip_sync_output_asset_id"], {"video"}, "lip-sync output")

    # audio refs + timeline tracks
    au = m.get("audio", {})
    if au.get("voice_asset_id"):
        check_ref(au["voice_asset_id"], {"audio"}, "audio voice")
    if au.get("music_asset_id"):
        check_ref(au["music_asset_id"], {"audio"}, "audio music")
    for t in au.get("tracks", []):
        a = check_ref(t["asset_id"], {"audio"}, f"audio track {t['id']}")
        check_span(t["timeline_start_ms"], t["timeline_end_ms"], f"audio track {t['id']} timeline")
        check_span(t["source_start_ms"], t["source_end_ms"], f"audio track {t['id']} source")
        if t["timeline_end_ms"] - t["timeline_start_ms"] != t["source_end_ms"] - t["source_start_ms"]:
            errors.append(f"audio track {t['id']} source/timeline duration mismatch")
        if t["timeline_end_ms"] > total_ms:
            errors.append(f"audio track {t['id']} ends after timeline")
        if a and a.get("duration_ms") is not None and t["source_end_ms"] > a["duration_ms"]:
            errors.append(f"audio track {t['id']} source exceeds asset duration")
    if not any(t["role"] == "voice" for t in au.get("tracks", [])):
        errors.append("audio tracks require a voice track")

    # rights / approvals fail-closed
    ap = m.get("approvals", {})
    if ap.get("publish") == "approved":
        if ap.get("asset_rights") != "approved" or ap.get("ai_label") != "approved":
            errors.append("publish approved requires asset_rights and ai_label approved")
        for a in m.get("assets", []):
            if a["rights_status"] != "cleared":
                errors.append(f"publish approved but asset {a['id']} rights_status={a['rights_status']}")
    if ap.get("asset_rights") == "approved":
        for a in m.get("assets", []):
            if a["rights_status"] != "cleared":
                errors.append(f"asset_rights approved but asset {a['id']} rights_status={a['rights_status']}")

    # revision: append-only chain, never overwrite (parent must differ from self)
    rev = m.get("revision", {})
    if rev.get("parent_id") and rev["parent_id"] == rev.get("id"):
        errors.append("revision parent_id equals own id")
    return errors


def verify_asset_files(m, root):
    """Hash-check real (non-fixture) assets whose origin is a path under root."""
    errors, skipped = [], []
    root = pathlib.Path(root)
    for a in m.get("assets", []):
        if a["provenance"] == "fixture" or a["origin"].startswith("fixture://"):
            skipped.append(a["id"])
            continue
        p = root / a["origin"]
        if not p.is_file():
            errors.append(f"asset {a['id']} file missing: {a['origin']}")
            continue
        digest = hashlib.sha256(p.read_bytes()).hexdigest()
        if digest != a["sha256"]:
            errors.append(f"asset {a['id']} sha256 mismatch")
    return errors, skipped


def main(argv):
    here = pathlib.Path(__file__).resolve().parent
    manifest_path = pathlib.Path(argv[1]) if len(argv) > 1 else here / "fixture-18s.json"
    m = json.loads(manifest_path.read_text())
    try:
        import jsonschema
        schema = json.loads((here / "manifest.schema.json").read_text())
        jsonschema.validate(m, schema)
        print("jsonschema: PASS")
    except ImportError:
        print("jsonschema: SKIPPED (not installed)")
    except Exception as e:  # jsonschema.ValidationError
        print(f"jsonschema: FAIL {e}")
        return 1
    errors = validate(m)
    if errors:
        print("semantic: FAIL")
        for e in errors:
            print(" -", e)
        return 1
    print("semantic: PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
