#!/usr/bin/env python3
"""gate — dot 판정(2026-12-19) 반영 게이트 고도화.

기존 게이트는 '이미지 존재'만 검사했다. 이 모듈이 추가로 강제한다:
1. 관련성: 장의 claim_keywords와 자산 태그(assets/asset-registry.json) 대조.
   교집합이 없으면 렌더 거부. 레지스트리에 없는 자산도 거부(출처 불명).
2. 동일 자산 크롭 반복: 같은 자산의 크롭(초점 거리<0.12 이고 줌 비율<1.35)이
   한 덱 안에서 반복되면 거부. 자산 1종이 덱의 절반 넘게 쓰이면 경고.
3. 생성 이미지 표기 강제: ai_generated 자산은 슬라이드 ai_label=true 필수
   (렌더러가 'AI 생성 이미지' 표식을 그림) + 캡션에 'AI 생성' 문구 필수.
4. 생성 결함: 레지스트리에 defects가 있는 자산은 슬라이드 defect_check
   (결함을 어떻게 피했는지) 없으면 거부.
5. 실증/캡처 슬롯: evidence_claim='실증'인데 캡처 슬롯이 비어 있으면
   미확인으로 거부. 일러스트 사용은 경고로 남긴다.
6. 릴스 실동작: claim_type='demo' 장면은 source_clip(원본 녹화) 없으면
   미확인으로 거부. 줌/전환/카운트업은 증거로 인정하지 않는다.
7. (회전2 dot) 주장-근거 연결: 전 장 evidence_source+checked_at 필수.
   AI 생성 자산은 라벨이 있어도 실증으로 세지 않는다(실증 주장 시 거부).
8. (회전2 dot) defect_check 선언과 별개로 defect_inspection(최종 렌더
   검수 결과) 필수. 파일이 달라도 dhash가 같으면 동일 자산으로 집계.
9. (회전2 dot) 금액 헤드라인은 최대/조건 등 한정 표기 없으면 거부.
   릴스 demo는 최종본 근거 프레임 구간+안전영역 확인 선언까지 필수.
10. (회전3 dot) 필드 존재가 아니라 최종본 가독성: 절세/환급 금액 주장은
    최대+납입/조건이 헤드라인 안에 있어야 하고(태그에만 있으면 묻힘),
    '실제 아님' 결함 자산은 ai_label_text에 그 사실을 명시해야 한다.
    크롭 집계는 원본 asset_id 기준, dhash 근접은 검수 후보 경고로만 쓴다.
11. (캡처 슬롯 스프린트) assets/captures/<slot>.png|jpg가 있으면 원고는
    생성 이미지 대신 그 캡처를 써야 한다(asset_kind='실제캡처',
    capture_panel=true, ai_label 제거). 실증 주장은 슬롯 파일과 실제
    이미지가 일치할 때만 허용하고, 캡처 장에 AI 표기가 남아 있으면
    거부한다. 캡처 사용 덱은 캡션에 '실제 캡처' 표기 필수.
    상태 동기화는 src/capture_slots.py (produce/render가 자동 실행).
"""
import hashlib, json, math, os, re
from pathlib import Path

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _load(name):
    path = Path(ROOT) / "assets" / name
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


# 모듈 로드 시점 값 (validate_*는 매번 새로 읽는다 — 캡처 파일이
# 새로 들어오면 재시작 없이 반영돼야 하기 때문)
REGISTRY = _load("asset-registry.json")
SLOTS = _load("capture-slots.json")
CROP_DIST_MIN = 0.12
CROP_ZOOM_RATIO_MIN = 1.35


def _norm(tags):
    return {str(t).strip().lower() for t in tags or []}


_fresh_cache = {}


def _fresh(name):
    path = os.path.join(ROOT, "assets", name)
    mtime = os.path.getmtime(path) if os.path.exists(path) else None
    if name not in _fresh_cache or _fresh_cache[name][0] != mtime:
        _fresh_cache[name] = (mtime, _load(name))
    return _fresh_cache[name][1]


def asset_meta(image_path, base=None):
    if image_path and image_path.startswith("studio-assets/"):
        match = re.fullmatch(r"studio-assets/([0-9a-f]{64})[.]png", image_path)
        if not match or not base:
            return None
        ident = match[1]
        root = Path(base).resolve()
        path = root / image_path
        descriptor = path.with_suffix(".json")
        if not path.resolve().is_relative_to(root) or not descriptor.resolve().is_relative_to(root):
            return None
        try:
            if path.stat().st_size > 20 * 1024 * 1024 or descriptor.stat().st_size > 8192:
                return None
            meta = json.loads(descriptor.read_text(encoding="utf-8"))
            if (not isinstance(meta, dict) or meta.get("asset_id") != ident or
                    meta.get("source") != "ai_generated" or not isinstance(meta.get("tags"), list) or
                    not isinstance(meta.get("rights"), str) or not meta["rights"].strip() or
                    hashlib.sha256(path.read_bytes()).hexdigest() != ident):
                return None
            return meta
        except (OSError, ValueError):
            return None
    return _fresh("asset-registry.json").get(os.path.basename(image_path or ""))


def usages(slide):
    """슬라이드가 실제로 그리는 (image, focus, zoom) 목록."""
    out = []
    items = slide.get("items") or []
    if slide.get("capture_panel") and slide.get("image"):
        # 캡처 패널 모드: 장 전체에서 캡처 1장이 증거로 그려진다
        # (steps 행 이미지/헤더 크롭 없음 — layouts와 일치시킬 것)
        return [(slide["image"], (0.5, 0.5), 1.0)]
    if slide.get("type") == "steps" and items:
        # 헤더 이미지 열 + 행별 슬롯
        if slide.get("image"):
            out.append((slide["image"], (0.5, 0.22), 2.0))
        foci = [(0.28, 0.26), (0.72, 0.30), (0.30, 0.72), (0.72, 0.74),
                (0.5, 0.5), (0.5, 0.28)]
        for i, it in enumerate(items):
            img = (it.get("image") if isinstance(it, dict) else None) \
                or slide.get("image")
            if img:
                focus = tuple(it.get("image_focus") or foci[i % len(foci)])
                zoom = it.get("image_zoom") or slide.get("image_zoom") or 2.3
                out.append((img, focus, zoom))
        return out
    if slide.get("image"):
        out.append((slide["image"],
                    tuple(slide.get("image_focus", (0.5, 0.5))),
                    slide.get("image_zoom", 1.0)))
    for it in items:
        if isinstance(it, dict) and it.get("image"):
            out.append((it["image"],
                        tuple(it.get("image_focus", (0.5, 0.5))),
                        it.get("image_zoom", 1.0)))
    return out


def _dhash(path):
    try:
        from PIL import Image
        im = Image.open(path).convert('L').resize((9, 8))
        px = list(im.getdata())
        bits = 0
        for r in range(8):
            for c in range(8):
                bits = (bits << 1) | (px[r*9+c] > px[r*9+c+1])
        return bits
    except Exception:
        return None


def validate_deck(doc, base=None):
    """카드 덱 게이트. (errors, warnings) 반환."""
    errors, warnings = [], []
    slides = doc.get("slides") or []
    all_crops = []  # (asset, focus, zoom, slide_no)
    asset_use_count = {}
    _hash_cache = {}
    uses_generated = False
    uses_capture = False
    slots = _fresh("capture-slots.json")
    for i, s in enumerate(slides, 1):
        tag = f"slide {i} ({s.get('type')})"
        claim = _norm(s.get("claim_keywords"))
        if not claim:
            errors.append(f"{tag}: claim_keywords 없음 — 장 주장을 선언해야 "
                          "자산 관련성을 검사할 수 있다")
        for img, focus, zoom in usages(s):
            name = os.path.basename(img)
            meta = asset_meta(img, base)
            if meta is None:
                errors.append(f"{tag}: 자산 '{name}'이 레지스트리에 없음 "
                              "(출처·태그 불명 자산 금지)")
                continue
            asset_use_count[name] = asset_use_count.get(name, 0) + 1
            if claim and not (claim & _norm(meta.get("tags"))):
                errors.append(
                    f"{tag}: 관련성 실패 — 주장 {sorted(claim)}와 자산 "
                    f"'{name}' 태그 {meta.get('tags')} 교집합 없음")
            if meta.get("source") == "ai_generated":
                uses_generated = True
                if s.get("ai_label") is not True:
                    errors.append(f"{tag}: AI 생성 자산 '{name}'인데 "
                                  "ai_label=true 표기 강제 미충족")
            if meta.get("source") == "real_capture":
                uses_capture = True
                if s.get("asset_kind") != "실제캡처":
                    errors.append(f"{tag}: 실제 캡처 '{name}'인데 "
                                  "asset_kind='실제캡처' 표기 없음")
                if s.get("capture_panel") is not True:
                    errors.append(f"{tag}: 실제 캡처 '{name}'은 "
                                  "capture_panel=true로 원본 비율 패널에 "
                                  "그려야 한다 (배경으로 묻기 금지)")
                if s.get("ai_label") is True:
                    errors.append(f"{tag}: 실제 캡처 '{name}' 장에 AI 표기가 "
                                  "남아 있다 — 캡처 교체 시 ai_label 제거")
            if meta.get("defects") and not s.get("defect_check"):
                errors.append(f"{tag}: 결함 있는 자산 '{name}' "
                              f"({'; '.join(meta['defects'])}) — "
                              "defect_check(회피 방법) 선언 필요")
            if meta.get("defects") and not s.get("defect_inspection"):
                errors.append(f"{tag}: 결함 자산 '{name}' 최종 렌더 검수 결과"
                              "(defect_inspection) 없음 — 선언과 검수는 다르다")
            if any("아님" in d for d in meta.get("defects", [])) and \
                    "아님" not in (s.get("ai_label_text") or ""):
                errors.append(f"{tag}: '{name}'은 실제 장면이 아니므로 "
                              "ai_label_text에 '실제 … 아님'을 명시해야 한다 "
                              "(작은 AI 표기만으로는 부족)")
            if meta.get("source") == "ai_generated" and \
                    s.get("evidence_claim") == "실증":
                errors.append(f"{tag}: AI 생성 자산 '{name}'은 라벨이 있어도 "
                              "실증으로 세지 않는다")
            ident = meta.get("asset_id", name)
            if base:
                h = _dhash(os.path.join(base, img))
                if h is not None and name not in _hash_cache:
                    for prev_name, prev_h in _hash_cache.items():
                        if bin(h ^ prev_h).count("1") <= 10:
                            warnings.append(
                                f"유사 자산 검수 후보: '{name}'와 '{prev_name}' "
                                "dhash 근접 — 같은 원본의 변형인지 확인")
                    _hash_cache[name] = h
            all_crops.append((ident, focus, zoom, i))
        if not s.get("evidence_source") or not s.get("checked_at"):
            errors.append(f"{tag}: 주장-근거 연결 없음 — evidence_source와 "
                          "checked_at(확인 시각) 필수")
        if s.get("type") in ("cover_photo", "cover_terminal"):
            hl = " ".join(s.get("headline", []))
            if "만 원" in hl and not any(k in hl for k in
                    ("최대", "조건", "지나면", "까지", "한도")):
                errors.append(f"{tag}: 금액 헤드라인에 한정 표기(최대/조건 등) "
                              "없음 — 조건 없는 확정 금액으로 읽힌다")
            if any(k in hl for k in ("절세", "환급", "공제")) and "만 원" in hl:
                if "최대" not in hl or not any(k in hl for k in
                        ("납입", "조건", "한도", "구간")):
                    errors.append(f"{tag}: 절세/환급 금액 조건이 헤드라인 안에 "
                                  "없음 — 태그에만 있으면 160/360px에서 묻힌다")
            vi = s.get("visual_inspection") or {}
            def _passed(v):
                return isinstance(v, str) and "통과" in v and \
                    "실패" not in v and "미확인" not in v
            if not (_passed(vi.get("thumb160")) and _passed(vi.get("width360"))
                    and vi.get("badge_consistent") is True):
                errors.append(f"{tag}: 커버 실렌더 검수 기록 없음 — 160px/360px에서 "
                              "핵심 조건·재연 표시 가독성과 배지-본문 모순 여부를 "
                              "visual_inspection에 남겨야 한다")
            if s.get("tag") and len(s["tag"]) > 26:
                errors.append(f"{tag}: 커버 태그 {len(s['tag'])}자 — 360px에서 "
                              "읽히지 않는 길이")
        slot = s.get("evidence_slot")
        if slot:
            info = slots.get(slot)
            if info is None:
                errors.append(f"{tag}: 알 수 없는 캡처 슬롯 '{slot}'")
            elif info.get("status") == "filled":
                slot_file = os.path.basename(info.get("file") or "")
                if os.path.basename(s.get("image") or "") != slot_file:
                    errors.append(
                        f"{tag}: 캡처 슬롯 '{slot}'에 파일({slot_file})이 "
                        "있는데 장 이미지가 그 캡처가 아니다 — "
                        "생성 이미지로 때우기 금지, 캡처로 교체하라")
                elif s.get("evidence_claim") != "실증":
                    warnings.append(f"{tag}: 캡처 슬롯 '{slot}' 채워졌는데 "
                                    "evidence_claim이 실증이 아님")
            elif s.get("evidence_claim") == "실증":
                errors.append(f"{tag}: 미확인 — '{slot}' 캡처가 비어 "
                              "있어 실증으로 쓸 수 없다 "
                              f"(필요: {info.get('need')})")
            else:
                warnings.append(f"{tag}: 캡처 슬롯 '{slot}' 비어 있음 "
                                "— 일러스트로만 사용, 게시 전 실캡처 "
                                "교체 백로그")
        if s.get("evidence_claim") == "실증" and not slot:
            errors.append(f"{tag}: 실증 주장인데 evidence_slot이 없다 — "
                          "실증은 캡처 슬롯 파일로만 성립한다")
    # 동일 자산 크롭 반복
    for a in range(len(all_crops)):
        for b in range(a + 1, len(all_crops)):
            n1, f1, z1, s1 = all_crops[a]
            n2, f2, z2, s2 = all_crops[b]
            if n1 != n2:
                continue
            dist = math.hypot(f1[0] - f2[0], f1[1] - f2[1])
            ratio = max(z1, z2) / min(z1, z2)
            if dist < CROP_DIST_MIN and ratio < CROP_ZOOM_RATIO_MIN:
                errors.append(
                    f"크롭 반복: '{n1}' slide {s1} 초점{f1} 줌{z1} ≈ "
                    f"slide {s2} 초점{f2} 줌{z2} (거리 {dist:.2f}, "
                    f"줌비 {ratio:.2f}) — 같은 장면 재사용 금지")
    total_uses = sum(asset_use_count.values()) or 1
    for name, cnt in asset_use_count.items():
        if cnt / total_uses > 0.6 and len(slides) >= 5:
            warnings.append(f"자산 편중: '{name}'이 전체 이미지 사용의 "
                            f"{cnt}/{total_uses} — 주제당 자산 1종 재사용 "
                            "격차 미해결")
    if uses_generated and "AI 생성" not in (doc.get("caption") or ""):
        errors.append("캡션에 'AI 생성' 표기 없음 — 생성 자산 사용 시 "
                      "캡션 표기 강제")
    if uses_capture and "실제 캡처" not in (doc.get("caption") or ""):
        errors.append("캡션에 '실제 캡처' 표기 없음 — 캡처 자산 사용 시 "
                      "캡션 표기 강제")
    if not uses_generated and "AI 생성 이미지입니다" in (doc.get("caption") or ""):
        warnings.append("생성 자산이 없는데 캡션에 AI 생성 표기가 남아 있다")
    return errors, warnings


def _resolve(path):
    """슬롯 경로 해석: ~/ 확장, ROOT 기준 상대경로 허용."""
    if not path:
        return None
    p = os.path.expanduser(path)
    return p if os.path.isabs(p) else os.path.join(ROOT, p)


def validate_clip_slots(doc, slug):
    """인물·실동작 클립 슬롯 게이트 (2026-12-19 슬롯 스프린트).

    원칙: 상단 실제 화면 / 하단 진행자 반반. 슬롯이 비면 정지 이미지로
    폴백하되 경고로 백로그를 강제한다(조용한 대체 금지).
    - presenter_clip.path 없음 → fallback_image 모션 스틸, 립싱크 없음,
      음성 없이 무음 자막 강제 (별도 TTS를 얹으면 립싱크가 깨진다).
    - audio='clip_own'은 생성 토킹 클립(kind=generated_talking)이 있을
      때만 허용. lip_sync='matched'도 마찬가지.
    - screen_clip.path 없음 → fallback_image/연출 시각화, 실증 아님.
      kind=capture인데 캡처 슬롯이 비어 있으면 미확인 거부.
    """
    errors, warnings = [], []
    scenes = doc.get("scenes") or []
    split = doc.get("layout") == "split_presenter"
    p_empty = s_empty = 0
    for i, sc in enumerate(scenes):
        tag = f"{slug} scene {i+1}"
        pc = sc.get("presenter_clip")
        if pc is None:
            if split:
                errors.append(f"{tag}: presenter_clip 슬롯 선언 없음 — "
                              "split_presenter 레이아웃은 슬롯 필수")
        elif not pc.get("path"):
            p_empty += 1
            fb = _resolve(pc.get("fallback_image"))
            if split and (not fb or not os.path.exists(fb)):
                errors.append(f"{tag}: presenter_clip 비었고 폴백 이미지"
                              f"({pc.get('fallback_image')})도 없음")
            if pc.get("audio") not in (None, "none"):
                errors.append(f"{tag}: 진행자 클립이 없는데 audio="
                              f"'{pc.get('audio')}' — 정지 이미지에 음성을 "
                              "얹으면 립싱크가 깨진다. 무음 자막으로 갈 것")
            if pc.get("lip_sync") == "matched":
                errors.append(f"{tag}: 클립 없이 lip_sync='matched' 주장 불가")
        else:
            if not os.path.exists(_resolve(pc["path"])):
                errors.append(f"{tag}: presenter_clip 파일 없음: {pc['path']}")
            if pc.get("audio") == "clip_own" and \
                    pc.get("kind") != "generated_talking":
                errors.append(f"{tag}: audio='clip_own'은 생성 토킹 클립"
                              "(kind=generated_talking)만 허용")
            if pc.get("audio") == "tts_overlay":
                errors.append(f"{tag}: 별도 TTS 얹기 금지 — 생성 클립 자체 "
                              "음성을 쓰거나 무음 자막으로 갈 것")
            if pc.get("lip_sync") == "matched" and \
                    pc.get("audio") != "clip_own":
                errors.append(f"{tag}: lip_sync='matched'인데 자체 음성이 "
                              "아님 — 싱크 주장을 철회하거나 클립을 재생성")
        scp = sc.get("screen_clip")
        if scp is None:
            if split:
                errors.append(f"{tag}: screen_clip 슬롯 선언 없음 — "
                              "split_presenter 레이아웃은 슬롯 필수")
        elif not scp.get("path"):
            s_empty += 1
            fb = _resolve(scp.get("fallback_image"))
            if split and (not fb or not os.path.exists(fb)):
                errors.append(f"{tag}: screen_clip 비었고 폴백 이미지"
                              f"({scp.get('fallback_image')})도 없음")
            if scp.get("evidence_claim") == "실증":
                errors.append(f"{tag}: 미확인 — screen_clip이 비어 있어 "
                              "실증으로 쓸 수 없다")
        else:
            if not os.path.exists(_resolve(scp["path"])):
                errors.append(f"{tag}: screen_clip 파일 없음: {scp['path']}")
            slot = scp.get("capture_slot")
            if scp.get("kind") == "capture" and slot and \
                    (SLOTS.get(slot) or {}).get("status") != "filled":
                errors.append(f"{tag}: 미확인 — kind=capture인데 캡처 슬롯 "
                              f"'{slot}'이 비어 있다")
    if scenes and p_empty:
        warnings.append(
            f"{slug}: presenter_clip {p_empty}/{len(scenes)}장 비어 있음 — "
            "정지 이미지 모션(팬/줌) 폴백, 립싱크 없음, 무음 자막 강제. "
            "토킹 클립 생성 백로그")
    if scenes and s_empty:
        warnings.append(
            f"{slug}: screen_clip {s_empty}/{len(scenes)}장 비어 있음 — "
            "정지 이미지/연출 시각화 폴백, 실동작 실증 아님. "
            "실캡처·녹화 백로그")
    return errors, warnings


def validate_reel(doc, slug, scene_assets):
    """릴스 게이트. scene_assets: 장면별 자산 파일명 목록."""
    errors, warnings = [], []
    scenes = doc.get("scenes") or []
    e, w = validate_clip_slots(doc, slug)
    errors += e; warnings += w
    if len(scene_assets) != len(scenes):
        errors.append(f"{slug}: 장면 수({len(scenes)})와 자산 수"
                      f"({len(scene_assets)}) 불일치")
    uses_generated = False
    for i, sc in enumerate(scenes):
        name = scene_assets[i] if i < len(scene_assets) else None
        meta = asset_meta(name) if name else None
        if name and meta is None:
            errors.append(f"{slug} scene {i+1}: 자산 '{name}' 레지스트리 없음")
            continue
        if meta and meta.get("source") == "ai_generated":
            uses_generated = True
        if sc.get("claim_type") == "demo":
            if not sc.get("source_clip"):
                errors.append(f"{slug} scene {i+1}: 미확인 — 실동작 주장이지만 "
                              "원본 녹화(source_clip) 없음. 줌/전환/카운트업은 "
                              "증거가 아니다")
            if not sc.get("evidence_frame_in_final"):
                errors.append(f"{slug} scene {i+1}: 최종 릴스에 근거 프레임이 "
                              "남는 구간(evidence_frame_in_final) 선언 없음")
            if sc.get("safe_area_checked") is not True:
                errors.append(f"{slug} scene {i+1}: 보호 조건이 크롭/광고 UI에 "
                              "가리지 않는지(safe_area_checked) 확인 선언 없음")
    if uses_generated and "AI 생성" not in (doc.get("caption") or ""):
        warnings.append(f"{slug}: 릴스 캡션에 'AI 생성' 표기 없음 "
                        "(렌더러가 자동 추가)")
    return errors, warnings
