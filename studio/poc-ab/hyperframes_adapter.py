"""A안 어댑터: 단일 project manifest(JSON) -> HyperFrames composition(index.html).

- manifest를 실제로 읽어 장면 트랙(placement/source 구간/transition/keyframes),
  S3-karaoke word cue, 오디오 트랙을 HyperFrames clip으로 변환한다.
- 렌더 전 manifest validator(jsonschema+semantic)+자산 해시+PoC 게이트를 통과해야 한다.
  approvals가 pending이어도 로컬 PoC 렌더만 허용하고 게시 경로는 열지 않는다(fail-closed).
- 알려진 제한: 장면이 연속(겹침 없음)이라 dissolve는 겹침 크로스페이드가 아니라
  들어오는 트랙의 fade-in으로 구현된다. manifest에 overlap 구간이 생기면 교체할 것.
사용: python3 hyperframes_adapter.py <manifest.json> <out_project_dir> [--audio-volume 1.0]
"""
import argparse
import hashlib
import html
import json
import pathlib
import shutil
import sys

# GSAP 로컬 번들 (CDN 의존 제거, 재현성·오프라인 안정성)
# - version: 3.15.0 (파일 헤더 "GSAP 3.15.0" 기준, HyperFrames 0.10.78 vendored 사본)
# - sha256: 92bb9a96476f983d212a2bc4f54c889039c1696dd4461d40a736860938570fbb
# - license: Copyright 2026 GreenSock, https://gsap.com/standard-license
GSAP_VENDOR = pathlib.Path(__file__).resolve().parent / "vendor" / "gsap-3.15.0" / "gsap.min.js"
GSAP_VERSION = "3.15.0"
GSAP_LICENSE = "GreenSock Standard License (https://gsap.com/standard-license)"

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "manifest"))
from validate_manifest import validate, verify_asset_files  # noqa: E402


def poc_gate(m):
    errors = []
    for q in m.get("qa_evidence", {}).get("measurements", []):
        if q.get("confidence") == 0 and q.get("manual_verdict") == "pass":
            errors.append("confidence=0인데 pass인 QA 측정")
    if any(t.get("role") == "voice" for t in m.get("audio", {}).get("tracks", [])) \
            and not m.get("audio", {}).get("voice_asset_id"):
        errors.append("voice track 존재하는데 voice_asset_id=null")
    return errors


def sec(ms):
    return f"{ms / 1000:.3f}".rstrip("0").rstrip(".") or "0"


def build(manifest_path, out_dir, audio_volume=1.0):
    m = json.loads(pathlib.Path(manifest_path).read_text())
    errors = validate(m) + poc_gate(m)
    file_errors, skipped = verify_asset_files(m, HERE)
    errors += file_errors
    if errors:
        raise SystemExit(f"manifest 검증 실패, 렌더 중단(fail-closed): {errors}")
    if m["approvals"].get("publish") == "approved":
        raise SystemExit("publish approved manifest는 이 PoC 어댑터로 렌더하지 않음")

    assets = {a["id"]: a for a in m["assets"]}
    canvas = m["canvas"]
    duration_ms = max(s["timeline_end_ms"] for s in m["scenes"])
    fps = canvas["fps"]["numerator"] / canvas["fps"]["denominator"]

    clips, tweens = [], []
    lane = {"top": 0, "bottom_creator": 1}
    for scene in m["scenes"]:
        for tr in scene["tracks"]:
            a = assets[tr["asset_id"]]
            p = tr["placement"]
            start, dur = scene["timeline_start_ms"], scene["timeline_end_ms"] - scene["timeline_start_ms"]
            clips.append(
                f'<video id="{tr["id"]}" class="clip" muted playsinline '
                f'src="{html.escape(a["origin"])}" data-start="{sec(start)}" '
                f'data-duration="{sec(dur)}" data-media-start="{sec(tr["source_start_ms"])}" '
                f'data-track-index="{lane.get(tr["role"], 2)}" '
                f'style="position:absolute;left:{p["x"]}px;top:{p["y"]}px;'
                f'width:{p["width"]}px;height:{p["height"]}px;object-fit:{tr["fit"]};'
                f'z-index:{p["z"] + 1}"></video>')
            trans = tr.get("transition_in") or {}
            if trans.get("type") == "dissolve" and trans.get("duration_ms"):
                d = trans["duration_ms"]
                tweens.append(
                    f'tl.fromTo("#{tr["id"]}",{{opacity:0}},'
                    f'{{opacity:1,duration:{sec(d)},ease:"none"}},{sec(start)});')
            by_prop = {}
            for kf in tr.get("keyframes", []):
                by_prop.setdefault(kf["property"], []).append(kf)
            for prop, kfs in by_prop.items():
                kfs.sort(key=lambda k: k["at_ms"])
                for prev, cur in zip(kfs, kfs[1:]):
                    if cur["interpolation"] == "hold":
                        tweens.append(
                            f'tl.set("#{tr["id"]}",{{{prop}:{cur["value"]}}},'
                            f'{sec(start + cur["at_ms"])});')
                    else:
                        tweens.append(
                            f'tl.fromTo("#{tr["id"]}",{{{prop}:{prev["value"]}}},'
                            f'{{{prop}:{cur["value"]},duration:{sec(cur["at_ms"] - prev["at_ms"])},'
                            f'ease:"none"}},{sec(start + prev["at_ms"])});')
                if len(kfs) == 1:
                    tweens.append(
                        f'tl.set("#{tr["id"]}",{{{prop}:{kfs[0]["value"]}}},'
                        f'{sec(start + kfs[0]["at_ms"])});')

    for cap in m["captions"]:
        for i, w in enumerate(cap["words"]):
            clips.append(
                f'<div id="cap-{cap["id"]}-w{i}" class="clip caption-word" '
                f'data-start="{sec(w["start_ms"])}" data-duration="{sec(w["end_ms"] - w["start_ms"])}" '
                f'data-track-index="3" data-caption-id="{cap["id"]}" '
                f'style="position:absolute;left:0;top:1660px;width:{canvas["width"]}px;'
                f'text-align:center;font-family:Inter,sans-serif;font-size:72px;font-weight:900;'
                f'color:#fff;text-shadow:0 4px 18px rgba(0,0,0,.85);z-index:10">'
                f'{html.escape(w["text"])}</div>')

    for tr in m["audio"]["tracks"]:
        a = assets[tr["asset_id"]]
        clips.append(
            f'<audio id="audio-{tr["id"]}" class="clip" src="{html.escape(a["origin"])}" '
            f'data-start="{sec(tr["timeline_start_ms"])}" '
            f'data-duration="{sec(tr["timeline_end_ms"] - tr["timeline_start_ms"])}" '
            f'data-media-start="{sec(tr["source_start_ms"])}" data-track-index="4" '
            f'data-volume="{audio_volume}"></audio>')

    doc = f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>{html.escape(m['project']['title'])}</title></head>
<body style="margin:0;background:#000">
<div id="root" data-composition-id="main" data-start="0" data-duration="{sec(duration_ms)}"
     data-width="{canvas['width']}" data-height="{canvas['height']}" data-fps="{fps:g}"
     style="position:relative;width:{canvas['width']}px;height:{canvas['height']}px;overflow:hidden;background:#000">
{chr(10).join(clips)}
</div>
<script src="vendor/gsap.min.js"></script>
<script>
window.__timelines = window.__timelines || {{}};
const tl = gsap.timeline({{paused: true}});
{chr(10).join(tweens)}
window.__timelines["main"] = tl;
</script>
</body></html>
"""
    out = pathlib.Path(out_dir)
    (out / "assets").mkdir(parents=True, exist_ok=True)
    for a in m["assets"]:
        src, dst = HERE / a["origin"], out / a["origin"]
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.is_symlink() or dst.exists():
            dst.unlink()
        dst.symlink_to(src.resolve())
    (out / "index.html").write_text(doc)
    gsap_sha = hashlib.sha256(GSAP_VENDOR.read_bytes()).hexdigest()
    (out / "vendor").mkdir(parents=True, exist_ok=True)
    shutil.copyfile(GSAP_VENDOR, out / "vendor" / "gsap.min.js")
    summary = {"manifest": str(manifest_path), "revision": m["revision"]["id"],
               "project_dir": str(out), "duration_ms": duration_ms, "fps": fps,
               "clips": len(clips), "tweens": tweens, "audio_volume": audio_volume,
               "gsap": {"version": GSAP_VERSION, "sha256": gsap_sha,
                        "license": GSAP_LICENSE, "src": "vendor/gsap.min.js"},
               "validator": "PASS", "skipped_assets": skipped,
               "approvals": m["approvals"]}
    (out / "adapter-summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("out_dir")
    ap.add_argument("--audio-volume", type=float, default=1.0)
    args = ap.parse_args()
    build(args.manifest, args.out_dir, args.audio_volume)
