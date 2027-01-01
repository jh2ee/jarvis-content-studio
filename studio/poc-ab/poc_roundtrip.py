"""A/B PoC 기준선: 더미 자산 생성 → 편집 → 저장 → 재열기 → 재편집 → 렌더 → 검증.

A안(HyperFrames+Studio)/B안(clawnify/OpenCut) 공통 입력과 편집 연산이
실제로 도는지 확인하는 대조군이다. 게시 경로는 열지 않는다.
"""
import copy
import hashlib
import json
import pathlib
import subprocess
import sys

HERE = pathlib.Path(__file__).resolve().parent
MANIFEST_DIR = HERE.parent / "manifest"
ASSETS = HERE / "assets"
OUT = HERE / "out"
sys.path.insert(0, str(MANIFEST_DIR))
from validate_manifest import validate, verify_asset_files  # noqa: E402


def sha256(p):
    return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()


def canonical(m):
    return json.dumps(m, sort_keys=True, ensure_ascii=False)


def run(cmd):
    print("+", " ".join(cmd))
    subprocess.run(cmd, check=True, capture_output=True, text=True)


def make_dummy_assets():
    ASSETS.mkdir(exist_ok=True)
    specs = [
        ("top-screen.mp4", ["-f", "lavfi", "-i",
         "testsrc2=size=1080x960:rate=30:duration=18"]),
        ("c3-presenter.mp4", ["-f", "lavfi", "-i",
         "smptebars=size=1080x960:rate=30:duration=18"]),
        ("c3-lipsync-output.mp4", ["-f", "lavfi", "-i",
         "gradients=size=1080x960:rate=30:duration=18:c0=0x202040:c1=0x806040"]),
    ]
    for name, src in specs:
        p = ASSETS / name
        if not p.exists():
            run(["ffmpeg", "-y", *src, "-c:v", "libx264", "-preset", "ultrafast",
                 "-crf", "28", "-pix_fmt", "yuv420p", str(p)])
    voice = ASSETS / "c4-voice.wav"
    if not voice.exists():
        run(["ffmpeg", "-y", "-f", "lavfi", "-i",
             "sine=frequency=220:sample_rate=48000:duration=18",
             "-c:a", "pcm_s16le", str(voice)])


def build_manifest():
    m = json.loads((MANIFEST_DIR / "fixture-18s.json").read_text())
    origins = {
        "top-screen": "assets/top-screen.mp4",
        "c3-presenter": "assets/c3-presenter.mp4",
        "c4-voice": "assets/c4-voice.wav",
        "c3-lipsync-output": "assets/c3-lipsync-output.mp4",
    }
    for a in m["assets"]:
        a["origin"] = origins[a["id"]]
        a["provenance"] = "illustrative"  # 로컬 생성 더미, 실자산 아님
        a["rights_status"] = "unverified"
        a["sha256"] = sha256(HERE / a["origin"])
    m["project"]["id"] = "poc-ab-18s"
    m["project"]["title"] = "A/B PoC 동일 입력 (더미 자산 18초)"
    m["revision"] = {"id": "rev-poc-0001", "parent_id": "rev-0002",
                     "created_at": "2026-12-31T11:52:00+09:00", "author": "muse"}
    return m


def poc_gate(m):
    """PR #16 잔여 제약: 스키마가 허용해도 PoC에서는 실패로 처리."""
    errors = []
    for q in m.get("qa_evidence", {}).get("measurements", []):
        if q.get("confidence") == 0 and q.get("manual_verdict") == "pass":
            errors.append("confidence=0인데 pass인 QA 측정")
    has_voice_track = any(t.get("role") == "voice"
                          for t in m.get("audio", {}).get("tracks", []))
    if has_voice_track and not m.get("audio", {}).get("voice_asset_id"):
        errors.append("voice track 존재하는데 voice_asset_id=null")
    return errors


def check(m, label):
    errors = validate(m) + poc_gate(m)
    file_errors, skipped = verify_asset_files(m, HERE)
    errors += file_errors
    print(f"[{label}] validator+poc_gate+hash: "
          f"{'PASS' if not errors else 'FAIL ' + str(errors)} (skipped={skipped})")
    if errors:
        raise SystemExit(1)
    return errors


def edit1(m):
    m = copy.deepcopy(m)
    s2_top = m["scenes"][1]["tracks"][0]
    s2_top["transition_in"] = {"type": "dissolve", "duration_ms": 300}
    s2_top["keyframes"] = [
        {"at_ms": 0, "property": "scale", "value": 1.0, "interpolation": "linear"},
        {"at_ms": 6000, "property": "scale", "value": 1.05, "interpolation": "linear"},
    ]
    m["revision"] = {"id": "rev-poc-0002", "parent_id": m["revision"]["id"],
                     "created_at": "2026-12-31T11:52:00+09:00", "author": "muse"}
    return m


def edit2(m):
    m = copy.deepcopy(m)
    m["captions"][2]["words"][-1]["end_ms"] = 17900
    m["scenes"][2]["tracks"][1]["keyframes"] = [
        {"at_ms": 0, "property": "opacity", "value": 1.0, "interpolation": "hold"}]
    m["revision"] = {"id": "rev-poc-0003", "parent_id": m["revision"]["id"],
                     "created_at": "2026-12-31T11:52:00+09:00", "author": "muse"}
    return m


def render_baseline(m):
    OUT.mkdir(exist_ok=True)
    out = OUT / "baseline-18s.mp4"
    run(["ffmpeg", "-y",
         "-i", str(ASSETS / "top-screen.mp4"),
         "-i", str(ASSETS / "c3-presenter.mp4"),
         "-i", str(ASSETS / "c4-voice.wav"),
         "-filter_complex", "[0:v][1:v]vstack=inputs=2[v]",
         "-map", "[v]", "-map", "2:a",
         "-c:v", "libx264", "-preset", "ultrafast", "-crf", "28",
         "-pix_fmt", "yuv420p", "-r", "30",
         "-c:a", "aac", "-shortest", str(out)])
    probe = subprocess.run(
        ["ffprobe", "-v", "quiet", "-print_format", "json",
         "-show_format", "-show_streams", str(out)],
        check=True, capture_output=True, text=True)
    return out, json.loads(probe.stdout)


def main():
    make_dummy_assets()
    m0 = build_manifest()
    (HERE / "manifest-poc.json").write_text(
        json.dumps(m0, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    check(m0, "input")

    m1 = edit1(m0)
    saved = OUT / "manifest-rev-poc-0002.json"
    OUT.mkdir(exist_ok=True)
    saved.write_text(json.dumps(m1, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    reopened = json.loads(saved.read_text())
    diff0 = canonical(m1) == canonical(reopened)
    print(f"[reopen] canonical diff=0: {diff0}")
    assert diff0
    check(reopened, "edit1-reopened")

    m2 = edit2(reopened)
    (OUT / "manifest-rev-poc-0003.json").write_text(
        json.dumps(m2, ensure_ascii=False, indent=2, sort_keys=True) + "\n")
    check(m2, "edit2")

    out, probe = render_baseline(m2)
    v = next(s for s in probe["streams"] if s["codec_type"] == "video")
    report = {
        "input_manifest_sha256": sha256(HERE / "manifest-poc.json"),
        "rev_poc_0002_sha256": sha256(saved),
        "rev_poc_0003_sha256": sha256(OUT / "manifest-rev-poc-0003.json"),
        "reopen_canonical_diff_zero": diff0,
        "assets": {a["id"]: a["sha256"] for a in m0["assets"]},
        "baseline_output": str(out.relative_to(HERE)),
        "baseline_output_sha256": sha256(out),
        "video": {k: v.get(k) for k in
                  ("codec_name", "width", "height", "avg_frame_rate")},
        "duration_sec": float(probe["format"]["duration"]),
        "approvals": m2["approvals"],
        "note": "baseline(FFmpeg 대조군)이며 A/B 결과 아님. 게시 경로 미개방.",
    }
    (OUT / "baseline-report.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
