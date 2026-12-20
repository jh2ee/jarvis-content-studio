#!/usr/bin/env python3
"""framework-v3 renderer: manuscript JSON -> PNG slides + preview.

Usage: python3 src/render.py <manuscript.json> <out_dir>
Stack: Python 3 + Pillow direct raster rendering (see ../STACK.md).
Validation encodes the reference grammar as hard gates: a manuscript
that breaks cover rules fails to render instead of shipping slop.
"""
import json, os, re, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image
from theme import THEMES
from layouts import LAYOUTS
from gate import validate_deck
import capture_slots

REQUIRED = {
    "cover_photo": ["headline"],
    "cover_terminal": ["headline", "lines"],
    "compare": ["title", "left", "right", "verdict"],
    "calc": ["title", "formula", "result", "bars"],
    "steps": ["title", "items"],
    "check": ["title", "items"],
    "cta": ["keyword", "post"],
}
COVERS = {"cover_photo", "cover_terminal"}


def validate(doc, base):
    errors, warnings = [], []
    acct = doc.get("account")
    if acct not in THEMES:
        errors.append(f"account '{acct}' has no theme (known: {list(THEMES)})")
    slides = doc.get("slides") or []
    if not slides:
        errors.append("slides is empty")
    for i, s in enumerate(slides, 1):
        typ = s.get("type")
        tag = f"slide {i} ({typ})"
        if typ not in LAYOUTS:
            errors.append(f"{tag}: unknown layout type")
            continue
        for field in REQUIRED[typ]:
            if field not in s:
                errors.append(f"{tag}: missing required field '{field}'")
        if s.get("image") and not os.path.exists(os.path.join(base, s["image"])):
            errors.append(f"{tag}: image not found: {s['image']}")
        # 품질 게이트 (lee 지시): 모든 장면에 주제 대상 이미지 필수.
        # 이미지 없는 장면 = 실패, 타이포 전용 장면 금지.
        items = s.get("items") or []
        items_all_img = bool(items) and all(
            isinstance(it, dict) and it.get("image") for it in items)
        if not s.get("image") and not items_all_img:
            errors.append(f"{tag}: 이미지 없는 장면=실패 "
                          "(주제 대상 이미지 필수, 타이포 전용 금지)")
        for item in s.get("items", []):
            if isinstance(item, dict) and item.get("image") and \
                    not os.path.exists(os.path.join(base, item["image"])):
                errors.append(f"{tag}: item image not found: {item['image']}")
        if typ in COVERS:
            if "body" in s:
                errors.append(f"{tag}: covers take no body copy "
                              "(reference grammar: headline 2 lines only)")
            hl = s.get("headline", [])
            if not (1 <= len(hl) <= 2):
                errors.append(f"{tag}: headline must be 1-2 lines, got {len(hl)}")
            joined = " ".join(hl)
            keys = re.findall(r"\*[^*]+\*", joined)
            if len(keys) != 1:
                errors.append(f"{tag}: exactly one *keyword* chunk must be "
                              f"inverted, got {len(keys)}")
            if not re.search(r"\d", joined) and not s.get("allow_no_number"):
                errors.append(f"{tag}: headline has no number hook "
                              "(set allow_no_number to override deliberately)")
            if s.get("tag") and len(s["tag"]) > 20:
                warnings.append(f"{tag}: tag longer than 20 chars")
        if typ == "calc":
            for b in s.get("bars", []):
                if not isinstance(b.get("value"), (int, float)):
                    errors.append(f"{tag}: bar value must be numeric: {b}")
        if typ in ("steps", "check") and not (2 <= len(s.get("items", [])) <= 6):
            warnings.append(f"{tag}: {len(s.get('items', []))} items — "
                            "rows get thin or sparse outside 2-6")
    # 게이트 고도화 (dot 판정): 관련성·크롭 반복·생성 표기·결함·캡처 슬롯
    g_errors, g_warnings = validate_deck(doc, base)
    errors += g_errors
    warnings += g_warnings
    return errors, warnings


def draw_ai_label(img, text=None, slide_type=None):
    """생성 이미지 표기 강제: 상단 중앙 'AI 생성 이미지' 표식."""
    from PIL import ImageDraw, ImageFont
    d = ImageDraw.Draw(img, "RGBA")
    label = text or "AI 생성 이미지"
    f = ImageFont.truetype(os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "..", "fonts",
        "Pretendard-Bold.otf"), 34)
    tw = d.textlength(label, font=f)
    if len(label) > 12 and slide_type in ("cover_photo", "cta", "compare"):
        x, y = 56, 128  # 긴 재연 표기는 칩 아래 왼쪽 (배지와 겹침 방지)
    elif len(label) > 12:
        x, y = img.width - tw - 48 - 56, 96
    else:
        x, y = (img.width - tw - 48) / 2, 30
    d.rounded_rectangle([x, y, x + tw + 48, y + 58], 29,
                        fill=(0, 0, 0, 150))
    d.text((x + 24, y + 8), label, font=f,
           fill=(255, 255, 255, 235))
    return img


def render(manuscript_path, out_dir):
    # 캡처 파일이 새로 들어왔으면 슬롯 상태/레지스트리부터 맞춘다
    capture_slots.sync()
    doc = json.load(open(manuscript_path))
    base = os.path.dirname(os.path.abspath(manuscript_path))
    errors, warnings = validate(doc, base)
    for w in warnings:
        print("WARN:", w)
    if errors:
        for e in errors:
            print("ERROR:", e)
        sys.exit(2)
    os.makedirs(out_dir, exist_ok=True)
    theme = THEMES[doc["account"]]
    images = []
    for i, s in enumerate(doc["slides"], 1):
        img = LAYOUTS[s["type"]](s, theme, doc["account"], i,
                                 len(doc["slides"]), base)
        if s.get("ai_label"):
            img = draw_ai_label(img, s.get("ai_label_text"), s.get("type"))
        path = os.path.join(out_dir, f"slide-{i}.png")
        img.save(path)
        images.append(img)
        print(f"  slide-{i}.png  {s['type']}")
    # contact-sheet preview
    cols = 3
    rows = (len(images) + cols - 1) // cols
    tw, th, gap = 540, 675, 18
    sheet = Image.new("RGB", (cols * tw + gap * (cols + 1),
                              rows * th + gap * (rows + 1)), (16, 16, 16))
    for i, img in enumerate(images):
        thumb = img.resize((tw, th), Image.LANCZOS)
        sheet.paste(thumb, (gap + (i % cols) * (tw + gap),
                            gap + (i // cols) * (th + gap)))
    sheet.save(os.path.join(out_dir, "preview.jpg"), quality=88)
    if doc.get("caption"):
        open(os.path.join(out_dir, "caption.txt"), "w").write(doc["caption"])
    print(f"rendered {len(images)} slides -> {out_dir}")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__)
        sys.exit(1)
    render(sys.argv[1], sys.argv[2])
