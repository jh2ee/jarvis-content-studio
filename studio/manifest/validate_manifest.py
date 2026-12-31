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


def _is_fixture(a):
    return a.get("provenance") == "fixture" and a.get("origin") == f"fixture://{a.get('id')}"


def _safe_relative_origin(origin):
    """Real assets are addressed by a plain relative path under the asset root.

    Absolute paths, ``..`` traversal, URI schemes, home/drive prefixes and
    backslash separators are all rejected here; verify_asset_files() repeats
    the check on the resolved filesystem path so symlinks cannot escape either.
    """
    if not isinstance(origin, str) or not origin or "://" in origin or "\\" in origin:
        return False
    if origin.startswith(("/", "~")) or ":" in origin.split("/")[0]:
        return False
    parts = pathlib.PurePosixPath(origin).parts
    return bool(parts) and all(p not in ("", ".", "..") for p in parts)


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

    # fixture / real-asset separation: provenance and origin must agree, a
    # fixture origin is bound to its own asset id, fixtures can never be
    # rights-cleared, and real assets need a safe relative origin path.
    for a in m.get("assets", []):
        fixture_origin = isinstance(a.get("origin"), str) and a["origin"].startswith("fixture://")
        if (a.get("provenance") == "fixture") != fixture_origin:
            errors.append(f"asset {a['id']} provenance/origin fixture mismatch "
                          f"(provenance={a.get('provenance')}, origin={a.get('origin')})")
        elif fixture_origin and not _is_fixture(a):
            errors.append(f"asset {a['id']} fixture origin must be fixture://{a['id']}")
        elif not fixture_origin and not _safe_relative_origin(a.get("origin")):
            errors.append(f"asset {a['id']} origin is not a safe relative path: {a.get('origin')}")
        if _is_fixture(a) and a.get("rights_status") == "cleared":
            errors.append(f"fixture asset {a['id']} cannot be rights-cleared")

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
        # placement rectangles of non-overlay tracks must not overlap, and in
        # the two-split format the top region must sit above the creator region
        placed = [t for t in s.get("tracks", []) if t["role"] != "overlay"]
        for i, t1 in enumerate(placed):
            for t2 in placed[i + 1:]:
                p, q = t1["placement"], t2["placement"]
                if (p["x"] < q["x"] + q["width"] and q["x"] < p["x"] + p["width"]
                        and p["y"] < q["y"] + q["height"] and q["y"] < p["y"] + p["height"]):
                    errors.append(f"scene {s['id']} tracks {t1['id']}/{t2['id']} placements overlap")
        tops = [t for t in placed if t["role"] == "top"]
        bottoms = [t for t in placed if t["role"] == "bottom_creator"]
        if tops and bottoms:
            tp, bp = tops[0]["placement"], bottoms[0]["placement"]
            if tp["y"] + tp["height"] > bp["y"]:
                errors.append(f"scene {s['id']} top region extends into bottom_creator region")
        creator_refs = {m.get("creator", {}).get("presenter_asset_id"),
                        m.get("creator", {}).get("lip_sync_output_asset_id")} - {None}
        for t in s.get("tracks", []):
            if t["role"] == "bottom_creator" and t["asset_id"] not in creator_refs:
                errors.append(f"track {t['id']} bottom_creator must reference the creator "
                              f"presenter/lip-sync asset, got {t['asset_id']}")
            if t["role"] == "top" and t["asset_id"] in creator_refs:
                errors.append(f"track {t['id']} top must not reference the creator asset {t['asset_id']}")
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

    # creator identity refs: C3 presenter / C4 voice are fixed for the
    # two-split format, and every voice reference must agree on one asset
    cr = m.get("creator", {})
    check_ref(cr.get("presenter_asset_id"), {"i2v", "t2v", "video"}, "creator presenter")
    check_ref(cr.get("voice_asset_id"), {"audio"}, "creator voice")
    if cr.get("lip_sync_output_asset_id"):
        check_ref(cr["lip_sync_output_asset_id"], {"video"}, "lip-sync output")
    if m["project"]["format"] == "two_split_creator":
        if cr.get("character_id") != "C3":
            errors.append(f"two-split creator character_id must be C3, got {cr.get('character_id')}")
        if cr.get("voice_id") != "C4":
            errors.append(f"two-split creator voice_id must be C4, got {cr.get('voice_id')}")
    creator_asset_ids = [cr.get(k) for k in
                         ("presenter_asset_id", "voice_asset_id", "lip_sync_output_asset_id") if cr.get(k)]
    if len(set(creator_asset_ids)) != len(creator_asset_ids):
        errors.append("creator presenter/voice/lip-sync assets must be distinct")
    tts_voice = m.get("audio", {}).get("tts", {}).get("voice")
    if tts_voice is not None and tts_voice != cr.get("voice_id"):
        errors.append(f"audio.tts.voice {tts_voice} != creator voice_id {cr.get('voice_id')}")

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
    if au.get("voice_asset_id") and au["voice_asset_id"] != cr.get("voice_asset_id"):
        errors.append(f"audio voice_asset_id {au['voice_asset_id']} != creator voice asset "
                      f"{cr.get('voice_asset_id')}")
    voice_tracks = sorted((t for t in au.get("tracks", []) if t["role"] == "voice"),
                          key=lambda t: t["timeline_start_ms"])
    if not voice_tracks:
        errors.append("audio tracks require a voice track")
    else:
        # voice must cover the whole timeline with no gap and no overlap,
        # and every voice track must be the one creator voice asset
        expect = 0
        for t in voice_tracks:
            if t["asset_id"] != cr.get("voice_asset_id"):
                errors.append(f"voice track {t['id']} asset {t['asset_id']} != creator voice asset "
                              f"{cr.get('voice_asset_id')}")
            if t["timeline_start_ms"] != expect:
                errors.append(f"voice track {t['id']} leaves a voice gap/overlap "
                              f"(starts {t['timeline_start_ms']}, expected {expect})")
            expect = max(expect, t["timeline_end_ms"])
        if expect != total_ms:
            errors.append(f"voice tracks end at {expect}ms, timeline is {total_ms}ms (voice gap)")

    # QA evidence: verdicts must agree with the measured offset (80ms pass /
    # 120ms rework, fixed in qc.lip_sync), frames and ms must agree at
    # eval_fps, a pass needs confidence + evidence, and the same window may
    # not carry two verdicts
    qa = m.get("qa_evidence", {})
    seen_windows = {}
    for meas in qa.get("measurements", []):
        label = f"qa measurement {meas.get('clip_id')} {meas.get('start_ms')}..{meas.get('end_ms')}"
        if meas.get("clip_id") not in assets:
            errors.append(f"{label} references missing asset: {meas.get('clip_id')}")
        check_span(meas["start_ms"], meas["end_ms"], label)
        if meas["end_ms"] > total_ms:
            errors.append(f"{label} ends after timeline {total_ms}ms")
        window = (meas.get("clip_id"), meas.get("start_ms"), meas.get("end_ms"))
        if window in seen_windows:
            errors.append(f"{label} duplicates an earlier measurement "
                          f"(verdicts {seen_windows[window]} vs {meas.get('manual_verdict')})")
        seen_windows[window] = meas.get("manual_verdict")
        expected_ms = meas["offset_frames"] * 1000.0 / meas["eval_fps"]
        if abs(meas["offset_ms"] - expected_ms) > 500.0 / meas["eval_fps"] + 1.0:
            errors.append(f"{label} offset_ms {meas['offset_ms']} inconsistent with "
                          f"offset_frames {meas['offset_frames']} at {meas['eval_fps']}fps")
        offset = abs(meas["offset_ms"])
        verdict = meas.get("manual_verdict")
        if offset >= 120 and verdict != "fail":
            errors.append(f"{label} offset {offset}ms >= 120ms must be fail, got {verdict}")
        elif 80 < offset < 120 and verdict not in ("manual_review", "fail"):
            errors.append(f"{label} offset {offset}ms in 80..120ms must be manual_review/fail, got {verdict}")
        if verdict == "pass" and (meas.get("confidence") is None or not meas.get("evidence_timecode")):
            errors.append(f"{label} pass requires confidence and evidence_timecode")

    # rights / approvals fail-closed: fixture assets can never reach publish,
    # and publish approval additionally requires complete, passing QA evidence
    ap = m.get("approvals", {})
    fixture_ids = [a["id"] for a in m.get("assets", []) if _is_fixture(a)]
    if ap.get("publish") == "approved":
        if ap.get("asset_rights") != "approved" or ap.get("ai_label") != "approved":
            errors.append("publish approved requires asset_rights and ai_label approved")
        if fixture_ids:
            errors.append(f"publish approved but fixture assets present: {fixture_ids}")
        for a in m.get("assets", []):
            if a["rights_status"] != "cleared":
                errors.append(f"publish approved but asset {a['id']} rights_status={a['rights_status']}")
        measurements = qa.get("measurements", [])
        if not measurements or any(x.get("manual_verdict") != "pass" for x in measurements):
            errors.append("publish approved requires QA measurements, all pass")
        if not qa.get("report_path") or not qa.get("commands") or not qa.get("tool_versions"):
            errors.append("publish approved requires QA report_path, commands and tool_versions")
    if ap.get("asset_rights") == "approved":
        if fixture_ids:
            errors.append(f"asset_rights approved but fixture assets present: {fixture_ids}")
        for a in m.get("assets", []):
            if a["rights_status"] != "cleared":
                errors.append(f"asset_rights approved but asset {a['id']} rights_status={a['rights_status']}")

    # revision: append-only chain, never overwrite (parent must differ from self)
    rev = m.get("revision", {})
    if rev.get("parent_id") and rev["parent_id"] == rev.get("id"):
        errors.append("revision parent_id equals own id")
    return errors


def verify_asset_files(m, root):
    """Hash-check real (non-fixture) assets whose origin is a path under root.

    Only a consistent fixture (provenance=fixture and origin=fixture://<id>)
    is skipped; a provenance/origin mismatch is an error, never a skip, so a
    real asset cannot dodge the hash check by relabelling itself. Real
    origins must be safe relative paths and, after symlink resolution, stay
    inside the resolved root.
    """
    errors, skipped = [], []
    root = pathlib.Path(root).resolve()
    for a in m.get("assets", []):
        if _is_fixture(a):
            skipped.append(a["id"])
            continue
        if a["provenance"] == "fixture" or a["origin"].startswith("fixture://"):
            errors.append(f"asset {a['id']} provenance/origin fixture mismatch")
            continue
        if not _safe_relative_origin(a["origin"]):
            errors.append(f"asset {a['id']} origin is not a safe relative path: {a['origin']}")
            continue
        p = (root / a["origin"]).resolve()
        if not p.is_relative_to(root):
            errors.append(f"asset {a['id']} origin escapes asset root: {a['origin']}")
            continue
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
        # fail-closed: without the schema check the manifest is not validated
        print("jsonschema: FAIL (not installed; refusing to skip schema validation)")
        return 1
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
