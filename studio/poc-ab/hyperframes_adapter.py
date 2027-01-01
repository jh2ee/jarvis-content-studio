"""A안 어댑터: 단일 project manifest(JSON) -> HyperFrames composition(index.html).

- manifest를 실제로 읽어 장면 트랙(placement/source 구간/transition/keyframes),
  S3-karaoke word cue, 오디오 트랙을 HyperFrames clip으로 변환한다.
- 렌더 전 manifest validator(jsonschema+semantic)+자산 해시+PoC 게이트를 통과해야 한다.
  approvals가 pending이어도 로컬 PoC 렌더만 허용하고 게시 경로는 열지 않는다(fail-closed).
- 지원 연산만 허용한다(fail-closed): 안전한 ID(영문 시작, 영숫자/-/_), 안전한 상대 경로,
  transition cut/dissolve/fade, keyframe opacity/scale/x/y/rotation_deg,
  interpolation hold/linear/ease_in_out(->power2.inOut). 그 외 값은 조용히 무시하거나
  다른 연산으로 바꾸지 않고 렌더를 중단한다.
- fixture 자산은 렌더 대상이 아니다. verify에서 skip된 자산이 있으면 존재하지 않는
  파일을 링크하지 않고 중단한다.
- 오디오 볼륨은 트랙별 gain_db를 반영한다: data-volume = --audio-volume * 10^(gain_db/20).
- GSAP 로컬 번들은 쓰기 전에 버전 헤더와 고정 SHA-256을 강제 검증한다.
  불일치면 index.html을 쓰거나 복사하지 않고 중단한다.
- 출력 폴더는 프로젝트 전용이어야 한다: 기존 비어 있지 않은 out_dir는 같은
  project id의 검증된 소유 마커가 있을 때만 교체하고, 관리되지 않은 기존
  폴더·다른 프로젝트 폴더·소스 트리(HERE) 내부/상위 경로·manifest를 포함하는
  경로는 교체하지 않고 중단한다(fail-closed).
- dissolve는 겹침 크로스페이드로 구현한다: 이전 장면의 같은 role·placement 트랙을
  전환 구간만큼 연장해 들어오는 트랙 위에 올리고 opacity 1->0으로 걷어낸다.
  들어오는 트랙은 불투명하게 깔리므로 중간 프레임에서 검은 배경으로 꺼지지 않는다.
  연속 장면이 아니거나, 짝 트랙이 없거나, 소스 구간을 연장할 수 없거나, 이전
  트랙에 opacity keyframe이 있으면 조용히 fade-in으로 바꾸지 않고 거부한다.
  fade는 검은 오버레이가 걷히는 fade-from-black으로 구현한다.
- 자막(S3-karaoke)은 하단 앵커로 둔다. 1줄 기준 상단은 캔버스 높이의 75%
  지점(1080x1920에서 top 1440px, 하단 여백 394px)이지만, 긴 자막이 여러 줄로
  감기면 위로 자라 하단 UI safe-zone(최소 360px 확보)을 침범하지 않는다
  (2026-12-31 v9 실프레임: top 앵커에서 3줄 자막 하단 여백 233px로 침범 확인).
  좌우 여백은 각 90px이다.
통합 export: 렌더된 raw MP4를 주면 같은 명령 안에서 loudnorm 2-pass
(측정 -> 보정 -> 재측정 검증)까지 수행한다. 최종 파일이 목표
-14.0±0.5 LUFS / TP ≤ -1.0 dBTP를 벗어나면 최종 파일을 만들지 않고
중단하며(fail-closed), 측정값은 <final>.loudness.json에 기록한다.
기존 final+sidecar 쌍은 sidecar의 final_sha256/raw_sha256 연결로
소유권이 확인될 때만 교체하고, sidecar 설치 실패 시 이전 쌍을 복원한다.
사용: python3 hyperframes_adapter.py <manifest.json> <out_project_dir> [--audio-volume 1.0]
      [--export-raw <rendered_raw.mp4> --export-final <final.mp4>]
"""
import argparse
import hashlib
import html
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

# GSAP 로컬 번들 (CDN 의존 제거, 재현성·오프라인 안정성)
# - version: 3.15.0 (파일 헤더 "GSAP 3.15.0" 기준, HyperFrames 0.10.78 vendored 사본)
# - sha256: 아래 고정값과 다르면 복사하지 않는다 (npm gsap 3.15.0 대조 완료)
# - license: Copyright 2026 GreenSock, https://gsap.com/standard-license
GSAP_VENDOR = pathlib.Path(__file__).resolve().parent / "vendor" / "gsap-3.15.0" / "gsap.min.js"
GSAP_VERSION = "3.15.0"
GSAP_SHA256 = "92bb9a96476f983d212a2bc4f54c889039c1696dd4461d40a736860938570fbb"
GSAP_LICENSE = "GreenSock Standard License (https://gsap.com/standard-license)"

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "manifest"))
from validate_manifest import validate, verify_asset_files, _safe_relative_origin  # noqa: E402

SAFE_ID = re.compile(r"[A-Za-z][A-Za-z0-9_-]*")
SUPPORTED_TRANSITIONS = {"cut", "dissolve", "fade"}
SUPPORTED_FITS = {"cover", "contain", "fill"}
SUPPORTED_ROLES = {"top", "bottom_creator", "full", "overlay"}
SUPPORTED_VIDEO_KINDS = {"video", "i2v", "t2v"}
# manifest keyframe property -> GSAP property
KEYFRAME_PROPS = {"opacity": "opacity", "scale": "scale", "x": "x", "y": "y",
                  "rotation_deg": "rotation"}
# manifest interpolation -> GSAP ease (hold는 tween이 아니라 set으로 처리)
INTERPOLATION_EASE = {"linear": "none", "ease_in_out": "power2.inOut"}
# 어댑터가 직접 생성하는 출력 경로. 자산 origin이 여기와 겹치면 생성 파일이
# 자산을 덮어써 해시 검증이 무의미해지므로 거부한다.
OWNERSHIP_MARKER = ".hyperframes-adapter-owned.json"
OWNERSHIP_MARKER_VERSION = 1
RESERVED_OUTPUT_PATHS = {"index.html", "adapter-summary.json", "vendor/gsap.min.js",
                         OWNERSHIP_MARKER}
RESERVED_OUTPUT_DIRS = {"vendor"}


def poc_gate(m):
    errors = []
    for q in m.get("qa_evidence", {}).get("measurements", []):
        if q.get("confidence") == 0 and q.get("manual_verdict") == "pass":
            errors.append("confidence=0인데 pass인 QA 측정")
    if any(t.get("role") == "voice" for t in m.get("audio", {}).get("tracks", [])) \
            and not m.get("audio", {}).get("voice_asset_id"):
        errors.append("voice track 존재하는데 voice_asset_id=null")
    return errors


def schema_errors(m):
    """jsonschema 검증. 스키마/라이브러리가 없으면 건너뛰지 않고 실패로 처리한다."""
    schema_path = HERE.parent / "manifest" / "manifest.schema.json"
    try:
        import jsonschema
    except ImportError:
        return ["jsonschema 미설치: 스키마 검증을 건너뛰지 않음(fail-closed)"]
    if not schema_path.is_file():
        return [f"manifest schema 없음: {schema_path}"]
    try:
        jsonschema.validate(m, json.loads(schema_path.read_text()))
    except Exception as e:  # jsonschema.ValidationError 등
        return [f"jsonschema FAIL: {e}"]
    return []


def verify_gsap():
    """쓰기 전 GSAP 버전 헤더 + 고정 해시 강제 검증. 통과 시 sha256 반환."""
    if not GSAP_VENDOR.is_file():
        raise SystemExit(f"GSAP 번들 없음, 렌더 중단(fail-closed): {GSAP_VENDOR}")
    data = GSAP_VENDOR.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != GSAP_SHA256:
        raise SystemExit(
            f"GSAP sha256 불일치, 복사하지 않고 중단(fail-closed): "
            f"expected {GSAP_SHA256}, got {digest}")
    if f"GSAP {GSAP_VERSION}".encode() not in data[:512]:
        raise SystemExit(
            f"GSAP 버전 헤더 불일치, 복사하지 않고 중단(fail-closed): "
            f"expected 'GSAP {GSAP_VERSION}' in file header")
    return digest


def adapter_gate(m, skipped):
    """어댑터가 실제로 지원하는 연산/값만 허용한다. 미지원은 무시하지 않고 거부."""
    errors = []
    if skipped:
        errors.append(f"fixture 자산은 렌더 대상이 아님(존재하지 않는 파일 링크 금지): {skipped}")

    def check_id(value, label):
        if not isinstance(value, str) or not SAFE_ID.fullmatch(value):
            errors.append(f"{label} id가 안전하지 않음(영문 시작, 영숫자/-/_만 허용): {value!r}")

    check_id(m.get("project", {}).get("id"), "project")
    check_id(m.get("revision", {}).get("id"), "revision")
    assets = {a["id"]: a for a in m.get("assets", [])}
    seen_origins = {}
    for a in m.get("assets", []):
        check_id(a.get("id"), "asset")
        origin = a.get("origin")
        if not _safe_relative_origin(origin):
            errors.append(f"asset {a.get('id')} origin이 안전한 상대 경로가 아님: {origin!r}")
            continue
        normalized = pathlib.PurePosixPath(origin).as_posix()
        if normalized in RESERVED_OUTPUT_PATHS or normalized.split("/")[0] in RESERVED_OUTPUT_DIRS:
            errors.append(f"asset {a.get('id')} origin이 생성 파일 예약 경로와 충돌: {origin!r}")
        if normalized in seen_origins:
            errors.append(f"asset origin 중복: {origin!r} ({seen_origins[normalized]} vs {a.get('id')})")
        else:
            seen_origins[normalized] = a.get("id")

    for scene_idx, scene in enumerate(m.get("scenes", [])):
        check_id(scene.get("id"), "scene")
        scene_dur = scene["timeline_end_ms"] - scene["timeline_start_ms"]
        for tr in scene.get("tracks", []):
            check_id(tr.get("id"), "track")
            if tr.get("role") not in SUPPORTED_ROLES:
                errors.append(f"track {tr.get('id')} role 미지원: {tr.get('role')!r}")
            if tr.get("fit") not in SUPPORTED_FITS:
                errors.append(f"track {tr.get('id')} fit 미지원: {tr.get('fit')!r}")
            a = assets.get(tr.get("asset_id"))
            if a is not None and a.get("kind") not in SUPPORTED_VIDEO_KINDS:
                errors.append(f"track {tr.get('id')} asset kind 미지원(video/i2v/t2v만): {a.get('kind')!r}")
            trans = tr.get("transition_in") or {}
            ttype, tdur = trans.get("type"), trans.get("duration_ms")
            if ttype not in SUPPORTED_TRANSITIONS:
                errors.append(f"track {tr.get('id')} transition 미지원: {ttype!r}")
            elif ttype == "cut" and tdur:
                errors.append(f"track {tr.get('id')} cut인데 duration_ms={tdur}")
            elif ttype in ("dissolve", "fade") and not (isinstance(tdur, int) and 0 < tdur <= scene_dur):
                errors.append(f"track {tr.get('id')} {ttype} duration_ms가 1..{scene_dur} 범위가 아님: {tdur!r}")
            if ttype == "dissolve" and isinstance(tdur, int) and 0 < tdur <= scene_dur:
                # 겹침 크로스페이드 전제 조건. 못 지키면 fade-in으로 조용히
                # 바꾸지 않고 거부한다(fail-closed).
                if scene_idx == 0:
                    errors.append(f"track {tr.get('id')} dissolve인데 이전 장면이 없음")
                else:
                    prev_scene = m["scenes"][scene_idx - 1]
                    prev_tracks = [t for t in prev_scene.get("tracks", [])
                                   if t.get("role") == tr.get("role")]
                    if prev_scene["timeline_end_ms"] != scene["timeline_start_ms"]:
                        errors.append(
                            f"track {tr.get('id')} dissolve인데 이전 장면과 연속이 아님")
                    elif len(prev_tracks) != 1:
                        errors.append(
                            f"track {tr.get('id')} dissolve 짝 트랙(role={tr.get('role')})이 "
                            f"이전 장면에 {len(prev_tracks)}개임")
                    else:
                        prev = prev_tracks[0]
                        prev_asset = assets.get(prev.get("asset_id")) or {}
                        if prev.get("placement") != tr.get("placement"):
                            errors.append(
                                f"track {tr.get('id')} dissolve 짝 트랙 placement가 다름")
                        if prev["source_end_ms"] + tdur > prev_asset.get("duration_ms", 0):
                            errors.append(
                                f"track {tr.get('id')} dissolve 연장 구간이 이전 트랙 "
                                f"소스 길이를 넘음")
                        # dissolve tween은 이전 트랙 opacity를 걷어내므로 이전
                        # 트랙 opacity keyframe과는 충돌한다. 들어오는 트랙
                        # opacity keyframe은 아래에 깔리는 값이라 충돌하지 않는다.
                        if any(kf.get("property") == "opacity"
                               for kf in prev.get("keyframes", [])):
                            errors.append(
                                f"track {tr.get('id')} dissolve와 이전 트랙 "
                                f"opacity keyframe이 충돌함")
            seen_kf = set()
            for kf in tr.get("keyframes", []):
                prop, interp, value = kf.get("property"), kf.get("interpolation"), kf.get("value")
                if prop not in KEYFRAME_PROPS:
                    errors.append(f"track {tr.get('id')} keyframe property 미지원: {prop!r}")
                if interp != "hold" and interp not in INTERPOLATION_EASE:
                    errors.append(f"track {tr.get('id')} keyframe interpolation 미지원: {interp!r}")
                if not isinstance(value, (int, float)) or isinstance(value, bool) \
                        or not math.isfinite(value):
                    errors.append(f"track {tr.get('id')} keyframe value가 유한한 숫자가 아님: {value!r}")
                elif prop == "opacity" and not (0 <= value <= 1):
                    errors.append(f"track {tr.get('id')} opacity 범위 밖(0..1): {value}")
                elif prop == "scale" and not (0 < value <= 10):
                    errors.append(f"track {tr.get('id')} scale 범위 밖(0..10): {value}")
                key = (prop, kf.get("at_ms"))
                if key in seen_kf:
                    errors.append(f"track {tr.get('id')} keyframe 중복: {key}")
                seen_kf.add(key)

    for cap in m.get("captions", []):
        check_id(cap.get("id"), "caption")
        if cap.get("style") != "S3-karaoke":
            errors.append(f"caption {cap.get('id')} style 미지원: {cap.get('style')!r}")

    for tr in m.get("audio", {}).get("tracks", []):
        check_id(tr.get("id"), "audio track")
        if tr.get("role") not in ("voice", "music"):
            errors.append(f"audio track {tr.get('id')} role 미지원: {tr.get('role')!r}")
        gain = tr.get("gain_db")
        if not isinstance(gain, (int, float)) or isinstance(gain, bool) \
                or not math.isfinite(gain) or not (-60 <= gain <= 12):
            errors.append(f"audio track {tr.get('id')} gain_db 범위 밖(-60..12): {gain!r}")
        a = assets.get(tr.get("asset_id"))
        if a is not None and a.get("kind") != "audio":
            errors.append(f"audio track {tr.get('id')} asset kind가 audio가 아님: {a.get('kind')!r}")

    # 생성 DOM id까지 포함해 유일성 강제 (cap-*/fade-*/audio-* 충돌 시 중복 DOM 방지)
    dom_ids = [("root", "composition root")]
    for scene in m.get("scenes", []):
        for tr in scene.get("tracks", []):
            dom_ids.append((tr.get("id"), f"track {tr.get('id')}"))
            if (tr.get("transition_in") or {}).get("type") == "fade":
                dom_ids.append((f"fade-{tr.get('id')}", f"fade overlay {tr.get('id')}"))
    for cap in m.get("captions", []):
        for i in range(len(cap.get("words", []))):
            dom_ids.append((f"cap-{cap.get('id')}-w{i}", f"caption word {cap.get('id')}#{i}"))
    for tr in m.get("audio", {}).get("tracks", []):
        dom_ids.append((f"audio-{tr.get('id')}", f"audio {tr.get('id')}"))
    seen_dom = {}
    for dom_id, label in dom_ids:
        if dom_id in seen_dom:
            errors.append(f"DOM id 중복: {dom_id!r} ({seen_dom[dom_id]} vs {label})")
        else:
            seen_dom[dom_id] = label
    return errors



def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _copy_asset_verified(src, dst, expected_sha256, label):
    """자산을 staging에 복사한 뒤 staged 파일 해시를 manifest 값과 재검증한다."""
    shutil.copyfile(src, dst)
    if expected_sha256:
        actual = _sha256_file(dst)
        if actual != expected_sha256:
            raise SystemExit(
                f"staged 자산 해시 불일치, 설치하지 않고 중단(fail-closed): {label} "
                f"expected {expected_sha256}, got {actual}")


def _assert_no_symlink_components(path):
    """출력 경로의 기존 구성 요소 중 심볼릭 링크가 있으면 거부한다.

    상위 디렉터리가 링크면 staging 설치가 의도한 트리 밖(외부 sentinel 등)을
    덮어쓸 수 있으므로, 링크를 따라가거나 제거하지 않고 중단한다.
    """
    cur = pathlib.Path(path.anchor)
    for part in path.parts[1:]:
        cur = cur / part
        if cur.is_symlink():
            raise SystemExit(
                f"out_dir 경로에 심볼릭 링크 구성 요소가 있음, 렌더 중단(fail-closed): {cur}")


def _assert_replaceable_out_dir(out, project_id, manifest_path):
    """기존 out_dir를 통째로 교체해도 되는지 검증한다 (fail-closed).

    - 소스 트리(HERE)의 내부·상위 경로나 manifest를 포함하는 경로는 거부한다.
    - 존재하지 않거나 비어 있는 폴더만 새로 쓸 수 있다.
    - 비어 있지 않은 기존 폴더는 같은 project id의 소유 마커가 실제 파일로
      존재하고 내용이 정확히 일치할 때만 교체한다. 관리되지 않은 폴더나
      다른 프로젝트의 폴더는 무관한 파일(sentinel 등)이 사라질 수 있어 거부한다.
    """
    _assert_no_symlink_components(out)
    if out == pathlib.Path(out.anchor):
        raise SystemExit(f"out_dir가 파일시스템 루트임, 렌더 중단(fail-closed): {out}")
    if out == HERE or HERE.is_relative_to(out) or out.is_relative_to(HERE):
        raise SystemExit(
            f"out_dir가 어댑터 소스 트리 내부/상위 경로임, 렌더 중단(fail-closed): {out}")
    manifest_abs = pathlib.Path(os.path.abspath(manifest_path))
    if manifest_abs == out or manifest_abs.is_relative_to(out):
        raise SystemExit(
            f"out_dir가 manifest를 포함함, 렌더 중단(fail-closed): {out}")
    if not out.exists() and not out.is_symlink():
        return
    if out.is_symlink() or not out.is_dir():
        raise SystemExit(
            f"기존 out_dir가 디렉터리가 아님, 교체 거부(fail-closed): {out}")
    if not any(out.iterdir()):
        return
    marker = out / OWNERSHIP_MARKER
    if marker.is_symlink() or not marker.is_file() or marker.stat().st_size > 4096:
        raise SystemExit(
            f"기존 out_dir에 검증된 소유 마커가 없음, 관리되지 않은 폴더 교체 거부"
            f"(fail-closed): {out}")
    try:
        data = json.loads(marker.read_text())
    except (OSError, ValueError):
        data = None
    expected = {"tool": "hyperframes_adapter",
                "marker_version": OWNERSHIP_MARKER_VERSION,
                "project_id": project_id}
    if data != expected:
        raise SystemExit(
            f"기존 out_dir 소유 마커가 이 프로젝트와 일치하지 않음, 교체 거부"
            f"(fail-closed): {out}")


def _install_staging(stage, out, project_id, manifest_path):
    """staging을 out으로 원자적으로 교체한다 (같은 파일시스템 내 rename).

    기존 out은 백업 이름으로 옮긴 뒤 staging을 제자리로 rename하고,
    성공하면 백업을 지운다. 실패하면 백업을 되돌린다. 링크를 따라가지
    않으므로 기존 out 안의 링크가 가리키는 외부 파일은 건드리지 않는다.
    교체 직전에도 소유 마커를 재검증해 빌드 도중 바뀐 폴더를 지우지 않는다.
    """
    _assert_replaceable_out_dir(out, project_id, manifest_path)
    backup = None
    if out.exists() or out.is_symlink():
        backup = out.parent / f".hf-backup-{os.getpid()}-{next(tempfile._get_candidate_names())}"
        os.rename(out, backup)
    try:
        os.rename(stage, out)
    except BaseException:
        if backup is not None and not out.exists():
            os.rename(backup, out)
        raise
    if backup is not None:
        if backup.is_dir() and not backup.is_symlink():
            shutil.rmtree(backup)
        else:
            backup.unlink()


def sec(ms):
    return f"{ms / 1000:.3f}".rstrip("0").rstrip(".") or "0"


def num(value):
    return f"{value:.6f}".rstrip("0").rstrip(".") or "0"


def build(manifest_path, out_dir, audio_volume=1.0):
    if not isinstance(audio_volume, (int, float)) or isinstance(audio_volume, bool) \
            or not math.isfinite(audio_volume) or not (0 <= audio_volume <= 10):
        raise SystemExit(f"--audio-volume 범위 밖(0..10), 렌더 중단(fail-closed): {audio_volume!r}")
    out = pathlib.Path(out_dir)
    m = json.loads(pathlib.Path(manifest_path).read_text())
    errors = schema_errors(m) + validate(m) + poc_gate(m)
    file_errors, skipped = verify_asset_files(m, HERE)
    errors += file_errors + adapter_gate(m, skipped)
    if errors:
        raise SystemExit(f"manifest 검증 실패, 렌더 중단(fail-closed): {errors}")
    if m["approvals"].get("publish") == "approved":
        raise SystemExit("publish approved manifest는 이 PoC 어댑터로 렌더하지 않음")
    # 어떤 파일도 쓰기 전에 출력 폴더 소유권과 GSAP 고정 버전/해시를 강제 검증한다.
    out_abs = pathlib.Path(os.path.abspath(out_dir))
    _assert_replaceable_out_dir(out_abs, m["project"]["id"], manifest_path)
    gsap_sha = verify_gsap()

    assets = {a["id"]: a for a in m["assets"]}
    canvas = m["canvas"]
    duration_ms = max(s["timeline_end_ms"] for s in m["scenes"])
    fps = canvas["fps"]["numerator"] / canvas["fps"]["denominator"]

    clips, tweens, transitions = [], [], []
    lane = {"top": 0, "bottom_creator": 1, "full": 0, "overlay": 2}
    # dissolve 겹침: 이전 장면 짝 트랙을 전환 구간만큼 연장한다(게이트 통과 전제).
    extensions, outgoing_for = {}, {}
    for idx in range(1, len(m["scenes"])):
        for tr in m["scenes"][idx]["tracks"]:
            trans = tr.get("transition_in") or {}
            if trans.get("type") == "dissolve":
                prev = next(t for t in m["scenes"][idx - 1]["tracks"]
                            if t["role"] == tr["role"])
                extensions[prev["id"]] = max(extensions.get(prev["id"], 0),
                                             trans["duration_ms"])
                outgoing_for[tr["id"]] = prev
    for scene in m["scenes"]:
        for tr in scene["tracks"]:
            a = assets[tr["asset_id"]]
            p = tr["placement"]
            start, dur = scene["timeline_start_ms"], scene["timeline_end_ms"] - scene["timeline_start_ms"]
            selector = json.dumps(f"#{tr['id']}")
            clips.append(
                f'<video id="{html.escape(tr["id"], quote=True)}" class="clip" muted playsinline '
                f'src="{html.escape(a["origin"], quote=True)}" data-start="{sec(start)}" '
                f'data-duration="{sec(dur + extensions.get(tr["id"], 0))}" '
                f'data-media-start="{sec(tr["source_start_ms"])}" '
                f'data-track-index="{lane[tr["role"]]}" '
                f'style="position:absolute;left:{p["x"]}px;top:{p["y"]}px;'
                f'width:{p["width"]}px;height:{p["height"]}px;object-fit:{tr["fit"]};'
                f'z-index:{p["z"] + 1}"></video>')
            trans = tr.get("transition_in") or {}
            if trans.get("type") == "dissolve":
                d = trans["duration_ms"]
                out_tr = outgoing_for[tr["id"]]
                out_selector = json.dumps(f"#{out_tr['id']}")
                # 연장된 이전 트랙을 들어오는 트랙 위에 올리고 걷어낸다.
                # 들어오는 트랙은 불투명하므로 중간에 검게 꺼지지 않는다.
                tweens.append(
                    f'tl.set({out_selector},{{zIndex:{p["z"] + 2}}},{sec(start)});')
                tweens.append(
                    f'tl.fromTo({out_selector},{{opacity:1}},'
                    f'{{opacity:0,duration:{sec(d)},ease:"none"}},{sec(start)});')
                transitions.append(
                    {"track": tr["id"], "type": "dissolve", "duration_ms": d,
                     "mode": "overlap crossfade (outgoing extended, "
                             "fades out over incoming)",
                     "outgoing_track": out_tr["id"], "overlap_ms": d})
            elif trans.get("type") == "fade":
                d = trans["duration_ms"]
                fade_id = f"fade-{tr['id']}"
                clips.append(
                    f'<div id="{html.escape(fade_id, quote=True)}" class="clip" '
                    f'data-start="{sec(start)}" data-duration="{sec(d)}" '
                    f'data-track-index="5" '
                    f'style="position:absolute;left:{p["x"]}px;top:{p["y"]}px;'
                    f'width:{p["width"]}px;height:{p["height"]}px;background:#000;'
                    f'z-index:{p["z"] + 2}"></div>')
                tweens.append(
                    f'tl.fromTo({json.dumps("#" + fade_id)},{{opacity:1}},'
                    f'{{opacity:0,duration:{sec(d)},ease:"none"}},{sec(start)});')
                transitions.append({"track": tr["id"], "type": "fade", "duration_ms": d,
                                    "mode": "fade-from-black overlay"})
            by_prop = {}
            for kf in tr.get("keyframes", []):
                by_prop.setdefault(kf["property"], []).append(kf)
            for prop, kfs in by_prop.items():
                gsap_prop = KEYFRAME_PROPS[prop]
                kfs.sort(key=lambda k: k["at_ms"])
                for prev, cur in zip(kfs, kfs[1:]):
                    if cur["interpolation"] == "hold":
                        # hold 구간 동안 prev 값을 먼저 적용해야 첫 값이 누락되지 않는다
                        tweens.append(
                            f'tl.set({selector},{{{gsap_prop}:{json.dumps(prev["value"])}}},'
                            f'{sec(start + prev["at_ms"])});')
                        tweens.append(
                            f'tl.set({selector},{{{gsap_prop}:{json.dumps(cur["value"])}}},'
                            f'{sec(start + cur["at_ms"])});')
                    else:
                        ease = INTERPOLATION_EASE[cur["interpolation"]]
                        tweens.append(
                            f'tl.fromTo({selector},{{{gsap_prop}:{json.dumps(prev["value"])}}},'
                            f'{{{gsap_prop}:{json.dumps(cur["value"])},'
                            f'duration:{sec(cur["at_ms"] - prev["at_ms"])},'
                            f'ease:"{ease}"}},{sec(start + prev["at_ms"])});')
                if len(kfs) == 1:
                    tweens.append(
                        f'tl.set({selector},{{{gsap_prop}:{json.dumps(kfs[0]["value"])}}},'
                        f'{sec(start + kfs[0]["at_ms"])});')

    caption_font_px = 72
    caption_line_height_px = round(caption_font_px * 1.2)
    caption_side_padding_px = 90
    # 하단 앵커: 1줄 상단은 높이 75% 지점이되, 하단 여백이 safe-zone
    # 최소치(360px) 아래로 내려가지 않게 강제한다. 여러 줄로 감기는
    # 긴 자막은 위로 자라므로 줄 수와 무관하게 하단 여백이 유지된다.
    caption_bottom_reserve_px = max(
        360, canvas["height"] - round(canvas["height"] * 0.75)
        - caption_line_height_px)
    caption_top_px = (canvas["height"] - caption_bottom_reserve_px
                      - caption_line_height_px)
    caption_layout = {
        "anchor": "bottom",
        "top_px": caption_top_px,
        "font_size_px": caption_font_px,
        "line_height_px": caption_line_height_px,
        "side_padding_px": caption_side_padding_px,
        "bottom_reserve_px": caption_bottom_reserve_px,
        "safe_zone_bottom_reserve_min_px": 360,
    }
    for cap in m["captions"]:
        for i, w in enumerate(cap["words"]):
            clips.append(
                f'<div id="cap-{html.escape(cap["id"], quote=True)}-w{i}" class="clip caption-word" '
                f'data-start="{sec(w["start_ms"])}" data-duration="{sec(w["end_ms"] - w["start_ms"])}" '
                f'data-track-index="3" data-caption-id="{html.escape(cap["id"], quote=True)}" '
                f'style="position:absolute;left:0;bottom:{caption_bottom_reserve_px}px;'
                f'width:{canvas["width"]}px;'
                f'box-sizing:border-box;padding:0 {caption_side_padding_px}px;'
                f'overflow-wrap:anywhere;'
                f'text-align:center;font-family:Inter,sans-serif;font-size:{caption_font_px}px;'
                f'line-height:1.2;font-weight:900;'
                f'color:#fff;text-shadow:0 4px 18px rgba(0,0,0,.85);z-index:10">'
                f'{html.escape(w["text"])}</div>')

    audio_tracks = []
    for tr in m["audio"]["tracks"]:
        a = assets[tr["asset_id"]]
        volume = audio_volume * 10 ** (tr["gain_db"] / 20)
        audio_tracks.append({"id": tr["id"], "gain_db": tr["gain_db"], "volume": round(volume, 6)})
        clips.append(
            f'<audio id="audio-{html.escape(tr["id"], quote=True)}" class="clip" '
            f'src="{html.escape(a["origin"], quote=True)}" '
            f'data-start="{sec(tr["timeline_start_ms"])}" '
            f'data-duration="{sec(tr["timeline_end_ms"] - tr["timeline_start_ms"])}" '
            f'data-media-start="{sec(tr["source_start_ms"])}" data-track-index="4" '
            f'data-volume="{num(volume)}"></audio>')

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
    # 안전한 staging: 먼저 임시 디렉터리에 전부 쓰고, 심볼릭 링크를 따라가지
    # 않는 설치 단계로만 out에 반영한다 (기존 index.html 링크로 외부 파일
    # 덮어쓰기 방지).
    _assert_replaceable_out_dir(out_abs, m["project"]["id"], manifest_path)
    out_abs.parent.mkdir(parents=True, exist_ok=True)
    _assert_replaceable_out_dir(out_abs, m["project"]["id"], manifest_path)
    stage = pathlib.Path(tempfile.mkdtemp(dir=out_abs.parent, prefix=".hf-stage-"))
    try:
        for a in m["assets"]:
            src = HERE / a["origin"]
            if not src.resolve().is_relative_to(HERE):
                raise SystemExit(f"asset 경로가 허용 범위를 벗어남, 렌더 중단(fail-closed): {a['origin']}")
            dst = stage / a["origin"]
            dst.parent.mkdir(parents=True, exist_ok=True)
            # 심볼릭 링크는 HyperFrames 렌더가 "프로젝트 폴더 밖"으로 판정해
            # 미디어를 누락시킨다(2026-12-31 실렌더 확인). 실제 파일로 복사한다.
            _copy_asset_verified(src, dst, a.get("sha256"), a["origin"])
        (stage / OWNERSHIP_MARKER).write_text(json.dumps(
            {"tool": "hyperframes_adapter",
             "marker_version": OWNERSHIP_MARKER_VERSION,
             "project_id": m["project"]["id"]},
            ensure_ascii=False, indent=2) + "\n")
        (stage / "index.html").write_text(doc)
        (stage / "vendor").mkdir(parents=True, exist_ok=True)
        shutil.copyfile(GSAP_VENDOR, stage / "vendor" / "gsap.min.js")
        summary_path_stage = stage / "adapter-summary.json"
        summary = {"manifest": str(manifest_path),
                   "manifest_sha256": _sha256_file(pathlib.Path(manifest_path)),
                   "index_html_sha256": hashlib.sha256(
                       doc.encode("utf-8")).hexdigest(),
                   "revision": m["revision"]["id"],
                   "project_dir": str(out), "duration_ms": duration_ms, "fps": fps,
                   "clips": len(clips), "tweens": tweens, "audio_volume": audio_volume,
                   "audio_tracks": audio_tracks, "transitions": transitions,
                   "caption_layout": caption_layout,
                   "gsap": {"version": GSAP_VERSION, "sha256": gsap_sha,
                            "license": GSAP_LICENSE, "src": "vendor/gsap.min.js"},
                   "validator": "PASS", "skipped_assets": skipped,
                   "ownership_marker": OWNERSHIP_MARKER,
                   "approvals": m["approvals"]}
        summary_path_stage.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
        _install_staging(stage, out_abs, m["project"]["id"], manifest_path)
    finally:
        if stage.exists():
            shutil.rmtree(stage, ignore_errors=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


LOUDNESS_TARGET_I = -14.0
LOUDNESS_TARGET_TP = -1.0
LOUDNESS_TARGET_LRA = 11.0
LOUDNESS_TOLERANCE = 0.5


def _parse_loudnorm_json(stderr_text):
    """ffmpeg loudnorm print_format=json 출력에서 마지막 JSON 블록을 파싱한다."""
    blocks = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", stderr_text, re.S)
    if not blocks:
        raise SystemExit("loudnorm 측정 JSON을 찾지 못함, export 중단(fail-closed)")
    try:
        data = json.loads(blocks[-1])
    except ValueError as e:
        raise SystemExit(f"loudnorm 측정 JSON 파싱 실패, export 중단(fail-closed): {e}")
    measured = {}
    for key in ("input_i", "input_tp", "input_lra", "input_thresh", "target_offset"):
        try:
            value = float(data[key])
        except (KeyError, TypeError, ValueError):
            raise SystemExit(
                f"loudnorm 측정값 {key} 없음/숫자 아님, export 중단(fail-closed): "
                f"{data.get(key)!r}")
        if not math.isfinite(value):
            raise SystemExit(
                f"loudnorm 측정값 {key}가 유한하지 않음(무음 등), export 중단"
                f"(fail-closed): {value}")
        measured[key] = value
    return measured


def measure_loudness(path, ffmpeg="ffmpeg"):
    """MP4 첫 오디오 스트림의 integrated LUFS/true peak를 loudnorm으로 측정한다."""
    proc = subprocess.run(
        [ffmpeg, "-hide_banner", "-nostdin", "-i", str(path),
         "-map", "0:a:0",
         "-af", f"loudnorm=I={LOUDNESS_TARGET_I:g}:TP={LOUDNESS_TARGET_TP:g}"
                f":LRA={LOUDNESS_TARGET_LRA:g}:print_format=json",
         "-f", "null", "-"],
        capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(
            f"loudnorm 측정 실패(오디오 스트림 없음 등), export 중단(fail-closed): "
            f"{proc.stderr.strip()[-500:]}")
    return _parse_loudnorm_json(proc.stderr)


EXPORT_TOOL = "hyperframes_adapter export_normalized (loudnorm 2-pass)"
EXPORT_RECORD_VERSION = 2
_SHA256_RE = re.compile(r"[0-9a-f]{64}")


def _export_pair_state(final, sidecar):
    """기존 final+sidecar 쌍이 이 어댑터의 이전 export인지 검증한다.

    둘 다 없을 때만 신규 export다. 하나만 있거나, sidecar가 파싱되지 않거나,
    tool/verdict/final_sha256/raw_sha256 연결이 현재 파일과 일치하지 않으면
    무관한 기존 파일로 보고 어느 쪽도 건드리지 않고 중단한다(fail-closed).
    반환값은 설치 직전 재검증용 서명(없으면 None)이다.
    """
    final_exists = final.exists() or final.is_symlink()
    sidecar_exists = sidecar.exists() or sidecar.is_symlink()
    if not final_exists and not sidecar_exists:
        return None
    if final_exists != sidecar_exists:
        raise SystemExit(
            f"export 대상 쌍이 불완전함(final 존재={final_exists}, "
            f"sidecar 존재={sidecar_exists}), 무관한 기존 파일 보호를 위해 "
            f"덮어쓰지 않고 중단(fail-closed): {final}")
    if final.is_symlink() or sidecar.is_symlink() \
            or not final.is_file() or not sidecar.is_file():
        raise SystemExit(
            f"export 대상이 실제 파일 쌍이 아님, 중단(fail-closed): {final}")
    if sidecar.stat().st_size > 65536:
        raise SystemExit(
            f"export sidecar가 비정상적으로 큼, 소유권 확인 불가로 중단"
            f"(fail-closed): {sidecar}")
    try:
        record = json.loads(sidecar.read_text())
    except (OSError, ValueError):
        record = None
    final_sha = _sha256_file(final)
    owned = (
        isinstance(record, dict)
        and record.get("tool") == EXPORT_TOOL
        and record.get("verdict") == "PASS"
        and record.get("final_sha256") == final_sha
        and isinstance(record.get("final_file"), str)
        and pathlib.Path(record["final_file"]).name == final.name
        and isinstance(record.get("raw_sha256"), str)
        and _SHA256_RE.fullmatch(record["raw_sha256"]) is not None
        and (record.get("manifest_revision") is None
             or isinstance(record.get("manifest_revision"), str)))
    if not owned:
        raise SystemExit(
            f"기존 export 쌍의 소유권을 확인할 수 없음(sidecar의 "
            f"tool/final_sha256/raw_sha256 연결 불일치), 무관한 기존 파일 "
            f"보호를 위해 덮어쓰지 않고 중단(fail-closed): {final}")
    return {"final_sha256": final_sha,
            "sidecar_sha256": _sha256_file(sidecar),
            "raw_sha256": record["raw_sha256"],
            "manifest_revision": record.get("manifest_revision")}


def _backup_file(src, prefix):
    fd, name = tempfile.mkstemp(dir=src.parent, prefix=prefix, suffix=".bak")
    os.close(fd)
    backup = pathlib.Path(name)
    try:
        backup.unlink()
        try:
            os.link(src, backup)
        except OSError:
            shutil.copyfile(src, backup)
            if _sha256_file(backup) != _sha256_file(src):
                raise SystemExit(
                    f"이전 export 백업 해시 불일치, 중단(fail-closed): {src}")
    except BaseException:
        if backup.exists():
            backup.unlink()
        raise
    return backup


def export_normalized(raw_path, final_path, ffmpeg="ffmpeg",
                      manifest_revision=None, expected_raw_sha256=None,
                      manifest_sha256=None, index_html_sha256=None):
    """렌더된 raw MP4를 loudnorm 2-pass로 보정한 최종 MP4를 만든다.

    1차 측정값으로 2차 보정 필터를 구성하고(영상 스트림 복사, AAC 48kHz),
    보정본을 다시 측정해 -14.0±0.5 LUFS / TP ≤ -1.0 dBTP를 통과할 때만
    설치한다. 기존 final+<final>.loudness.json 쌍은 sidecar의
    final_sha256/raw_sha256 연결로 소유권이 확인될 때만 교체하고,
    무관한 기존 파일(sentinel 등)은 어느 쪽도 덮어쓰지 않는다.
    sidecar 설치가 실패하면 이전 export 쌍을 그대로 복원한다.
    sidecar에는 raw SHA와 manifest revision 연결을 기록한다.
    manifest_sha256/index_html_sha256을 주면 manifest -> composition ->
    raw render -> final export 해시 연결이 sidecar 하나로 추적된다.
    """
    if manifest_revision is not None and not isinstance(manifest_revision, str):
        raise SystemExit(
            f"manifest_revision은 문자열이어야 함, 중단(fail-closed): "
            f"{manifest_revision!r}")
    if expected_raw_sha256 is not None and (
            not isinstance(expected_raw_sha256, str)
            or _SHA256_RE.fullmatch(expected_raw_sha256) is None):
        raise SystemExit(
            f"expected_raw_sha256 형식 오류, 중단(fail-closed): "
            f"{expected_raw_sha256!r}")
    for label, value in (("manifest_sha256", manifest_sha256),
                         ("index_html_sha256", index_html_sha256)):
        if value is not None and (
                not isinstance(value, str)
                or _SHA256_RE.fullmatch(value) is None):
            raise SystemExit(
                f"{label} 형식 오류, 중단(fail-closed): {value!r}")
    raw = pathlib.Path(raw_path)
    final = pathlib.Path(os.path.abspath(final_path))
    sidecar = final.with_name(final.name + ".loudness.json")
    if raw.is_symlink() or not raw.is_file():
        raise SystemExit(f"export raw MP4가 실제 파일이 아님, 중단(fail-closed): {raw}")
    if final.suffix.lower() != ".mp4":
        raise SystemExit(f"export 최종 파일은 .mp4여야 함, 중단(fail-closed): {final}")
    if pathlib.Path(os.path.abspath(raw)) == final:
        raise SystemExit("export raw와 최종 경로가 같음, 중단(fail-closed)")
    if final.is_symlink() or sidecar.is_symlink():
        raise SystemExit(f"export 최종 경로가 심볼릭 링크임, 중단(fail-closed): {final}")
    raw_sha256 = _sha256_file(raw)
    if expected_raw_sha256 is not None and raw_sha256 != expected_raw_sha256:
        raise SystemExit(
            f"export raw SHA가 기대값과 다름, 중단(fail-closed): "
            f"expected {expected_raw_sha256}, got {raw_sha256}")
    final.parent.mkdir(parents=True, exist_ok=True)
    _assert_no_symlink_components(final)
    # 인코딩 전에 소유권부터 확인해 무관한 기존 쌍이면 즉시 중단한다.
    previous = _export_pair_state(final, sidecar)

    raw_measured = measure_loudness(raw, ffmpeg)
    gain_db = LOUDNESS_TARGET_I - raw_measured["input_i"]
    # 선형 보정으로 true peak 목표를 넘기면 dynamic으로 낮춘다(조용한 왜곡 금지).
    linear = raw_measured["input_tp"] + gain_db <= LOUDNESS_TARGET_TP
    loudnorm_filter = (
        f"loudnorm=I={LOUDNESS_TARGET_I:g}:TP={LOUDNESS_TARGET_TP:g}"
        f":LRA={LOUDNESS_TARGET_LRA:g}"
        f":measured_I={raw_measured['input_i']:.2f}"
        f":measured_TP={raw_measured['input_tp']:.2f}"
        f":measured_LRA={raw_measured['input_lra']:.2f}"
        f":measured_thresh={raw_measured['input_thresh']:.2f}"
        f":offset={raw_measured['target_offset']:.2f}"
        f":linear={'true' if linear else 'false'},aresample=48000")

    fd, tmp_name = tempfile.mkstemp(dir=final.parent, prefix=".hf-export-",
                                    suffix=".mp4")
    os.close(fd)
    tmp = pathlib.Path(tmp_name)
    sidecar_tmp = None
    backups = []
    try:
        proc = subprocess.run(
            [ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(raw),
             "-map", "0:v:0", "-map", "0:a:0", "-c:v", "copy",
             "-af", loudnorm_filter, "-c:a", "aac", "-b:a", "192k",
             "-ar", "48000", "-movflags", "+faststart", str(tmp)],
            capture_output=True, text=True)
        if proc.returncode != 0:
            raise SystemExit(
                f"loudnorm 보정 인코딩 실패, export 중단(fail-closed): "
                f"{proc.stderr.strip()[-500:]}")
        final_measured = measure_loudness(tmp, ffmpeg)
        if abs(final_measured["input_i"] - LOUDNESS_TARGET_I) > LOUDNESS_TOLERANCE \
                or final_measured["input_tp"] > LOUDNESS_TARGET_TP:
            raise SystemExit(
                f"보정 후 측정값이 목표 밖이라 최종 파일을 만들지 않음(fail-closed): "
                f"{final_measured['input_i']:.2f} LUFS / "
                f"{final_measured['input_tp']:.2f} dBTP "
                f"(목표 {LOUDNESS_TARGET_I:g}±{LOUDNESS_TOLERANCE:g} LUFS, "
                f"TP ≤ {LOUDNESS_TARGET_TP:g} dBTP)")
        if _sha256_file(raw) != raw_sha256:
            raise SystemExit(
                "export 도중 raw 파일이 바뀜, raw SHA 연결 보장 불가로 중단"
                "(fail-closed)")
        summary = {
            "tool": EXPORT_TOOL,
            "record_version": EXPORT_RECORD_VERSION,
            "manifest_revision": manifest_revision,
            "manifest_sha256": manifest_sha256,
            "index_html_sha256": index_html_sha256,
            "raw_file": str(raw), "raw_sha256": raw_sha256,
            "raw_size_bytes": raw.stat().st_size,
            "raw_measured": raw_measured,
            "filter": loudnorm_filter, "linear": linear,
            "video": "stream copy (no re-encode)",
            "audio": "aac 192k 48kHz",
            "target": {"integrated_lufs": LOUDNESS_TARGET_I,
                       "tolerance_lufs": LOUDNESS_TOLERANCE,
                       "true_peak_max_dbtp": LOUDNESS_TARGET_TP,
                       "lra": LOUDNESS_TARGET_LRA},
            "final_file": str(final), "final_sha256": _sha256_file(tmp),
            "final_size_bytes": tmp.stat().st_size,
            "final_measured": final_measured,
            "verdict": "PASS",
        }
        fd, sidecar_tmp_name = tempfile.mkstemp(
            dir=final.parent, prefix=".hf-loudness-", suffix=".json")
        sidecar_tmp = pathlib.Path(sidecar_tmp_name)
        with os.fdopen(fd, "w") as f:
            f.write(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
            f.flush()
            os.fsync(f.fileno())
        # 설치 직전 재검증: 인코딩 도중 기존 쌍이 바뀌었으면 덮어쓰지 않는다.
        _assert_no_symlink_components(final)
        if _export_pair_state(final, sidecar) != previous:
            raise SystemExit(
                "export 도중 기존 final/sidecar 쌍이 바뀜, 덮어쓰지 않고 중단"
                "(fail-closed)")
        if previous is not None:
            backups = [_backup_file(final, ".hf-export-prev-"),
                       _backup_file(sidecar, ".hf-loudness-prev-")]
        os.replace(tmp, final)
        try:
            os.replace(sidecar_tmp, sidecar)
        except BaseException as e:
            # sidecar 설치 실패 시 이전 export 쌍을 복원한다.
            if backups:
                os.replace(backups[0], final)
                backups[0] = None
            elif final.exists():
                final.unlink()
            raise SystemExit(
                f"sidecar 설치 실패로 이전 export를 복원하고 중단"
                f"(fail-closed): {e}")
        summary["loudness_record"] = str(sidecar)
    finally:
        if tmp.exists():
            tmp.unlink()
        if sidecar_tmp is not None and sidecar_tmp.exists():
            sidecar_tmp.unlink()
        for backup in backups:
            if backup is not None and backup.exists():
                backup.unlink()
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("manifest")
    ap.add_argument("out_dir")
    ap.add_argument("--audio-volume", type=float, default=1.0)
    ap.add_argument("--export-raw", help="렌더된 raw MP4 (통합 export 입력)")
    ap.add_argument("--export-final", help="loudnorm 보정 최종 MP4 경로")
    ap.add_argument("--export-expected-raw-sha256",
                    help="export raw의 기대 SHA-256 (불일치 시 중단)")
    args = ap.parse_args()
    if bool(args.export_raw) != bool(args.export_final):
        ap.error("--export-raw와 --export-final은 함께 지정해야 합니다")
    build_summary = build(args.manifest, args.out_dir, args.audio_volume)
    if args.export_raw:
        export_normalized(args.export_raw, args.export_final,
                          manifest_revision=build_summary["revision"],
                          expected_raw_sha256=args.export_expected_raw_sha256,
                          manifest_sha256=build_summary["manifest_sha256"],
                          index_html_sha256=build_summary["index_html_sha256"])
