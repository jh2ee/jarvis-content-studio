#!/usr/bin/env python3
"""contact-sheet.jpg (카드 전체 + 릴스 커버), before-after-v3.jpg (v1 vs v3),
thumb-160.jpg (160px 피드 썸네일 가독성 테스트)."""
import glob, json, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw
from render_reels import cover_jpg, ASSET, font
from theme import THEMES

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SLUGS = ["01-molmoweb2", "02-ram-local-model", "03-pension-irp",
         "04-hometown-donation", "05-hybe-lightstick-popup"]
BG = (14, 14, 14)

# ---- contact sheet ----
tw, th, gap, label_h = 300, 375, 14, 44
max_cols = 8
rows = []
for slug in SLUGS:
    slides = sorted(glob.glob(os.path.join(
        ROOT, "produced/cards", slug, "slide-*.png")),
        key=lambda p: int(p.split("-")[-1].split(".")[0]))
    rows.append((slug, slides))
W = gap + max_cols * (tw + gap)
reel_h = 533
H = sum(label_h + th + gap for _ in rows) + label_h + reel_h + gap * 2
sheet = Image.new("RGB", (W, H), BG)
d = ImageDraw.Draw(sheet)
y = gap
for slug, slides in rows:
    d.text((gap, y), f"CARDS  {slug}  ({len(slides)}장)",
           font=font("bold", 30), fill=(255, 255, 255))
    y += label_h
    for i, p in enumerate(slides):
        im = Image.open(p).resize((tw, th), Image.LANCZOS)
        sheet.paste(im, (gap + i * (tw + gap), y))
    y += th + gap
d.text((gap, y), "REELS  covers (1080x1920)", font=font("bold", 30),
       fill=(255, 255, 255))
y += label_h
for i, slug in enumerate(SLUGS):
    cp = os.path.join(ROOT, "produced/reels", slug, "cover.jpg")
    if False:
        im = Image.open(cp)
    else:
        doc = json.load(open(os.path.join(ROOT, "manuscripts/reels",
                                          slug + ".json")))
        acct = doc["account"].lstrip("@")
        im = cover_jpg(slug, doc, THEMES[acct], acct,
                       os.path.join(ROOT, "assets", ASSET[slug] + ".webp"))
    im = im.resize((tw, reel_h), Image.LANCZOS)
    sheet.paste(im, (gap + i * (tw + gap), y))
sheet.save(os.path.join(ROOT, "produced/contact-sheet.jpg"), quality=87)
print("contact-sheet", sheet.size)

# ---- before / after (v1 2026-12-19 vs v3) ----
v1 = os.path.join(ROOT, "..", "2026-12-19/produced/cards",
                  "03-jay-logy-pension-irp")
v3 = os.path.join(ROOT, "produced/cards/03-pension-irp")
pairs = [(os.path.join(v1, "slide-1.png"), os.path.join(v3, "slide-1.png"),
          "커버"),
         (os.path.join(v1, "slide-3.png"), os.path.join(v3, "slide-3.png"),
          "내지 (계산)")]
bw, bh, lab = 660, 825, 64
ba = Image.new("RGB", (gap + 2 * (bw + gap), lab + 2 * (bh + lab) + gap), BG)
d = ImageDraw.Draw(ba)
d.text((gap, 14), "v1 (2026-12-19, 폐기)", font=font("xbold", 38),
       fill=(255, 120, 110))
d.text((gap + bw + gap, 14), "v3 (이미지 필수 게이트)", font=font("xbold", 38),
       fill=(140, 255, 170))
y = lab
for a, b, name in pairs:
    for j, p in enumerate([a, b]):
        im = Image.open(p).convert("RGB").resize((bw, bh), Image.LANCZOS)
        ba.paste(im, (gap + j * (bw + gap), y))
    d.text((gap, y + bh + 10), name, font=font("bold", 32),
           fill=(255, 255, 255))
    y += bh + lab
ba.save(os.path.join(ROOT, "produced/before-after-v3.jpg"), quality=88)
print("before-after", ba.size)

# ---- 160px thumbnail test (피드 크롭 재현) ----
thumbs = []
for slug in SLUGS:
    im = Image.open(os.path.join(ROOT, "produced/cards", slug,
                                 "slide-1.png")).resize((160, 200),
                                                        Image.LANCZOS)
    thumbs.append((slug, im))
ts = Image.new("RGB", (5 * 176 + 16, 200 + 64), (240, 240, 240))
d = ImageDraw.Draw(ts)
for i, (slug, im) in enumerate(thumbs):
    ts.paste(im, (16 + i * 176, 16))
    d.text((16 + i * 176, 224), slug.split("-")[0], font=font("bold", 22),
           fill=(20, 20, 20))
ts.save(os.path.join(ROOT, "produced/thumb-160.jpg"), quality=92)
print("thumb-160", ts.size)
