#!/usr/bin/env python3
"""Reels renderer v3: manuscripts/reels/*.json -> produced/reels/<slug>/reel.mp4

1080x1920, 무음 자막. 모든 장면 주제 대상 이미지 풀블리드(장마다 다른
초점/줌 크롭) + 대형 자막 오버레이 + 숫자 카운트업.
모션: 장면별 켄번스(줌인/줌아웃/팬 교대), xfade 전환, 자막 슬라이드인+페이드,
상단 진행바. 정지 카드 이어붙이기 금지 (lee 지시).
"""
import json, os, re, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont, ImageFilter
from theme import THEMES
from gate import validate_reel

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.join(ROOT, "fonts")
W, H, FPS = 1080, 1920, 30
XFADE = 0.45

ASSET = {"01-molmoweb2": "terminal-cover", "02-ram-local-model": "ram-cover",
         "03-pension-irp": "pension-cover",
         "04-hometown-donation": "hometown-cover",
         "05-hybe-lightstick-popup": "hybe-cover"}
# 장면별 카운트업 숫자 (prefix, 목표값, suffix) — 없으면 None
STATS = {
    "01-molmoweb2": [("확장 기본 약 ", 550, "개"), None, None,
                     ("확장 기본 약 ", 550, "개"),
                     None, None],
    "02-ram-local-model": [("파일 약 ", 20, "GB"), None,
                           ("70B 파일 ≈ ", 40, "GB+"), None, None, None],
    "03-pension-irp": [("최대 ", 148, ".5만 원"), ("합산 ", 900, "만 원"),
                       ("최대 ", 148, ".5만 원"), None, None, None, None],
    "04-hometown-donation": [("답례품 최대 ", 6, "만 원 상당"),
                             ("최대 합계 ", 20, ".4만 원어치"),
                             None, None, None, None],
    "05-hybe-lightstick-popup": [None, None, None, None, None],
}
FOCI = [(0.5, 0.42), (0.32, 0.3), (0.7, 0.62), (0.36, 0.7), (0.68, 0.34),
        (0.5, 0.52)]
ZOOMS = [1.0, 1.35, 1.6, 1.3, 1.55, 1.1]
# 연금 자산은 좌상단 "2025"를 프레임 밖으로 밀어야 함
FOCI_BY_SLUG = {"03-pension-irp": [(0.56, 0.6), (0.62, 0.62), (0.45, 0.68),
                                   (0.68, 0.6), (0.6, 0.72), (0.56, 0.62)]}
ZOOMS_BY_SLUG = {"03-pension-irp": [1.3, 1.5, 1.6, 1.45, 1.6, 1.3]}
COVER_CROP = {"03-pension-irp": ((0.56, 0.6), 1.3)}
# 회전1 자산 다양화: 장면별 자산 (주제당 1종 재사용 완화)
SCENE_ASSETS = {
 "01-molmoweb2": ["terminal-cover","molmo-browser","molmo-browser","terminal-cover","molmo-browser","terminal-cover"],
 "02-ram-local-model": ["ram-cover"]*6,
 "03-pension-irp": ["pension-cover","pension-calc","pension-calc","pension-calc","pension-cover","pension-calc","pension-cover"],
 "04-hometown-donation": ["hometown-cover","hometown-gift","hometown-gift","hometown-cover","hometown-gift","hometown-cover"],
 "05-hybe-lightstick-popup": ["hybe-cover","hybe-reservation","hybe-reservation","hybe-cover","hybe-reservation"],
}
AI_LABELS = {
 "01-molmoweb2": "연출 화면 · 실제 실행 아님",
 "02-ram-local-model": "연출 화면 · 실측 아님",
 "04-hometown-donation": "AI 생성 · 답례품 연출 이미지",
 "05-hybe-lightstick-popup": "AI 재연 · 실제 행사장 아님",
}
SCENE_FOCI = [(0.52,0.45),(0.35,0.4),(0.68,0.62),(0.36,0.68),(0.66,0.35),(0.5,0.55)]
SCENE_ZOOMS = [1.1,1.4,1.6,1.35,1.55,1.15]


def font(weight, size):
    names = {"black": "Pretendard-Black.otf", "xbold": "Pretendard-ExtraBold.otf",
             "bold": "Pretendard-Bold.otf", "semi": "Pretendard-SemiBold.otf"}
    return ImageFont.truetype(os.path.join(FONT, names[weight]), size)


def crop_cover(path, w, h, focus, zoom):
    img = Image.open(path).convert("RGB")
    scale = max(w / img.width, h / img.height) * zoom
    img = img.resize((round(img.width * scale), round(img.height * scale)),
                     Image.LANCZOS)
    x = int((img.width - w) * focus[0]); y = int((img.height - h) * focus[1])
    return img.crop((x, y, x + w, y + h))


def gradient_scrim(img, y0, y1, max_alpha, flip=False):
    h = y1 - y0
    grad = Image.new("L", (1, h))
    for i in range(h):
        t = i / max(1, h - 1)
        grad.putpixel((0, i), int(max_alpha * t ** 1.3))
    if flip:
        grad = grad.transpose(Image.FLIP_TOP_BOTTOM)
    ov = Image.new("RGBA", (img.width, h), (0, 0, 0, 0))
    ov.putalpha(grad.resize((img.width, h)))
    img.paste(ov, (0, y0), ov)


def chip(d, t, account):
    label = "@" + account
    f = font("bold", 40)
    tw = d.textlength(label, font=f)
    d.rounded_rectangle([48, 64, 48 + tw + 92, 64 + 72], 36,
                        fill=(255, 255, 255, 255))
    d.ellipse([48 + 26, 64 + 24, 48 + 50, 64 + 48], fill=t["accent"] + (255,))
    d.text((48 + 64, 64 + 13), label, font=f, fill=t["on_paper"] + (255,))


def fit(lines, weight, max_w, start, floor=54):
    size = start
    while size > floor:
        f = font(weight, size)
        d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        if max(d.textlength(l, font=f) for l in lines) <= max_w:
            break
        size -= 4
    return size


def overlay_png(slug, scene, i, total, t, account, cta_keyword):
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gradient_scrim(img, 980, H, 242)
    gradient_scrim(img, 0, 300, 150, flip=True)
    d = ImageDraw.Draw(img)
    chip(d, t, account)
    _ai_label(d, label=AI_LABELS.get(slug, "AI 생성 이미지"))
    d.text((W - 56, 78), f"{i + 1} / {total}", font=font("semi", 38),
           fill=(255, 255, 255, 235), anchor="ra")
    is_cta = (i == total - 1)
    if is_cta and cta_keyword:
        kw = cta_keyword
        ksize = fit([kw], "black", 760, 250, floor=110)
        f = font("black", ksize)
        tw = d.textlength(kw, font=f)
        bw, bh = tw + 150, ksize * 1.38
        bx, by = (W - bw) / 2, 700
        d.text((W / 2, by - 96), "댓글에", font=font("xbold", 64),
               fill=(255, 255, 255, 255), anchor="ma")
        d.rounded_rectangle([bx, by, bx + bw, by + bh], 40,
                            fill=t["accent"] + (255,))
        d.text((W / 2, by + bh / 2 - ksize * 0.06), kw, font=f,
               fill=t["on_accent"] + (255,), anchor="mm")
    lines = [p.strip() for p in scene["subtitle"].split(" / ")]
    size = fit(lines, "xbold", W - 120, 98)
    lh = size * 1.24
    y = H - 300 - lh * len(lines)
    d.rectangle([56, y - 44, 56 + 84, y - 44 + 16], fill=t["accent"] + (255,))
    for line in lines:
        d.text((59, y + 5), line, font=font("xbold", size),
               fill=(0, 0, 0, 190))
        d.text((56, y), line, font=font("xbold", size),
               fill=(255, 255, 255, 255))
        y += lh
    return img


def _ai_label(d, y=150, label="AI 생성 이미지"):
    f = font("bold", 34)
    tw = d.textlength(label, font=f)
    x = (W - tw - 48) / 2
    d.rounded_rectangle([x, y, x + tw + 48, y + 58], 29, fill=(0,0,0,150))
    d.text((x + 24, y + 8), label, font=f, fill=(255,255,255,235))


def cover_jpg(slug, doc, t, account, asset_path):
    focus, zoom = COVER_CROP.get(slug, ((0.52, 0.45), 1.05))
    img = crop_cover(asset_path, W, H, focus, zoom).convert("RGBA")
    gradient_scrim(img, 900, H, 246)
    gradient_scrim(img, 0, 300, 150, flip=True)
    d = ImageDraw.Draw(img)
    chip(d, t, account)
    _ai_label(d, label=AI_LABELS.get(slug, "AI 생성 이미지"))
    headline = doc["cover"]["headline"]
    lines = headline.split("\n")
    kw = doc["cover"].get("keyword", "")
    plain = [l for l in lines]
    size = fit(plain, "xbold", W - 112, 118, floor=64)
    lh = size * 1.22
    y = H - 260 - lh * len(lines)
    for line in lines:
        if kw and kw in line:
            pre, post = line.split(kw, 1)
            x = 56
            f = font("xbold", size)
            if pre:
                d.text((x, y), pre, font=f, fill=(255, 255, 255, 255))
                x += d.textlength(pre, font=f)
            tw = d.textlength(kw, font=f)
            d.rounded_rectangle([x - 8, y + size * 0.02, x + tw + 24,
                                 y + size * 1.18], size * 0.14,
                                fill=t["accent"] + (255,))
            d.text((x + 8, y + size * 0.06), kw, font=f,
                   fill=t["on_accent"] + (255,))
            x += tw + 32
            if post:
                d.text((x, y), post, font=f, fill=(255, 255, 255, 255))
        else:
            d.text((56, y), line, font=font("xbold", size),
                   fill=(255, 255, 255, 255))
        y += lh
    return img.convert("RGB")


def parse_t(s):
    a, b = s.replace("s", "").split("-")
    return float(a), float(b)


def render(slug):
    doc = json.load(open(os.path.join(ROOT, "manuscripts/reels",
                                      slug + ".json")))
    account = doc["account"].lstrip("@")
    t = THEMES[account]
    asset = os.path.join(ROOT, "assets", ASSET[slug] + ".webp")
    scene_assets = SCENE_ASSETS.get(slug, [ASSET[slug]] * len(doc["scenes"]))
    if "AI 생성" not in doc.get("caption", ""):
        doc["caption"] += "\n\n※ 일부 이미지는 AI 생성 이미지입니다."
    g_errors, g_warnings = validate_reel(
        doc, slug, [a + ".webp" for a in scene_assets])
    for w in g_warnings: print("WARN:", w)
    if g_errors:
        for e in g_errors: print("ERROR:", e)
        raise SystemExit(2)
    out = os.path.join(ROOT, "produced/reels", slug)
    work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)
    scenes = doc["scenes"]
    spans = [parse_t(s["t"]) for s in scenes]
    durs = [b - a for a, b in spans]
    total_dur = doc["duration_sec"]
    # xfade 겹침만큼 각 장면을 늘려 최종 길이가 원고 duration과 같게
    starts, acc = [], 0.0
    for i, dur in enumerate(durs):
        starts.append(acc)
        acc += dur - (XFADE if i < len(durs) - 1 else 0)
    final_dur = acc

    bg_files, ov_files = [], []
    for i, scene in enumerate(scenes):
        s_asset = os.path.join(ROOT, "assets", scene_assets[i] + ".webp")
        if slug == "03-pension-irp" and scene_assets[i] == "pension-cover":
            focus, zoom = (0.56, 0.6), 1.3  # 달력 연도 프레임 밖으로
        else:
            focus = SCENE_FOCI[i % len(SCENE_FOCI)]
            zoom = SCENE_ZOOMS[i % len(SCENE_ZOOMS)]
        bg = crop_cover(s_asset, 1350, 2400, focus, zoom)
        bp = os.path.join(work, f"bg-{i}.jpg")
        bg.save(bp, quality=90); bg_files.append(bp)
        op = os.path.join(work, f"ov-{i}.png")
        overlay_png(slug, scene, i, len(scenes), t, account,
                    doc.get("cta_keyword")).save(op)
        ov_files.append(op)
    cover_jpg(slug, doc, t, account, asset).save(
        os.path.join(out, "cover.jpg"), quality=90)
    open(os.path.join(out, "caption.txt"), "w").write(doc["caption"])
    json.dump(doc, open(os.path.join(out, "manuscript.json"), "w"),
              ensure_ascii=False, indent=1)

    inputs, fc = [], []
    for bp in bg_files:
        inputs += ["-i", bp]
    for i, op in enumerate(ov_files):
        inputs += ["-loop", "1", "-framerate", str(FPS), "-t",
                   f"{durs[i]:.2f}", "-i", op]
    inputs += ["-f", "lavfi", "-t", f"{final_dur:.2f}",
               "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    n = len(scenes)
    for i in range(n):
        frames = int(round(durs[i] * FPS))
        mode = i % 4
        if mode == 0:    # 줌인 (후크 장면은 더 빠르게)
            z = f"min(1+0.20*on/{frames},1.20)"
            x = "iw/2-(iw/zoom/2)"; y = "ih/2-(ih/zoom/2)"
        elif mode == 1:  # 줌아웃
            z = f"max(1.20-0.20*on/{frames},1.0)"
            x = "iw/2-(iw/zoom/2)"; y = "ih/2-(ih/zoom/2)"
        elif mode == 2:  # 팬 →
            z = "1.16"; x = f"(iw-iw/zoom)*on/{frames}"; y = "ih/2-(ih/zoom/2)"
        else:            # 팬 ← + 살짝 줌인
            z = f"min(1.08+0.10*on/{frames},1.18)"
            x = f"(iw-iw/zoom)*(1-on/{frames})"; y = "ih/2-(ih/zoom/2)"
        fc.append(f"[{i}:v]zoompan=z='{z}':x='{x}':y='{y}':d={frames}"
                  f":s={W}x{H}:fps={FPS},format=yuv420p,setsar=1[v{i}]")
    cur, offset = "v0", 0.0
    trans = ["fade", "slideleft", "wipeleft", "fade", "slideup"]
    for i in range(1, n):
        offset += durs[i - 1] - XFADE
        fc.append(f"[{cur}][v{i}]xfade=transition={trans[(i-1) % len(trans)]}"
                  f":duration={XFADE}:offset={offset:.2f}[x{i}]")
        cur = f"x{i}"
    for i in range(n):
        st, en = starts[i], starts[i] + durs[i]
        fade_in = 0.05 if i == 0 else 0.35
        fc.append(f"[{n + i}:v]format=rgba,"
                  f"fade=t=in:st=0:d={fade_in}:alpha=1,"
                  f"fade=t=out:st={max(0.0, durs[i] - XFADE - 0.25):.2f}:d=0.3:alpha=1,"
                  f"setpts=PTS+{st:.2f}/TB[ov{i}]")
        slide = 0 if i == 0 else 70
        fc.append(f"[{cur}][ov{i}]overlay=x=0:"
                  f"y='max(0,(1-(t-{st:.2f})/0.4))*{slide}':"
                  f"enable='between(t,{st:.2f},{en:.2f})'[o{i}]")
        cur = f"o{i}"
    accent_hex = "%02x%02x%02x" % t["accent"]
    stats = STATS.get(slug, [])
    for i, stat in enumerate(stats):
        if not stat or i >= n:
            continue
        pre, target, suf = stat
        st, en = starts[i], starts[i] + durs[i]
        expr = (f"min({target}\\,{target}*max(0\\,(t-{st + 0.15:.2f}))/1.3)")
        text = f"{pre}%{{eif\\:{expr}\\:d}}{suf}"
        final_text = f"{pre}{target}{suf}"
        _d = ImageDraw.Draw(Image.new("RGB", (8, 8)))
        stat_size = 176
        while stat_size > 90 and _d.textlength(
                final_text, font=font("xbold", stat_size)) > W - 110:
            stat_size -= 8
        fc.append(
            f"[{cur}]drawtext=fontfile={FONT}/Pretendard-ExtraBold.otf:"
            f"text='{text}':fontsize={stat_size}:fontcolor=0x{accent_hex}:"
            f"borderw=4:bordercolor=black@0.55:shadowx=0:shadowy=6:"
            f"shadowcolor=black@0.6:x=(w-text_w)/2:y=300:"
            f"enable='between(t,{st + 0.1:.2f},{en - 0.35:.2f})'[s{i}]")
        cur = f"s{i}"
    fc.append(f"[{cur}]drawbox=x=0:y=0:w='iw*t/{final_dur:.2f}':h=12:"
              f"color=0x{accent_hex}@0.95:t=fill[final]")
    script = os.path.join(work, "filter.txt")
    open(script, "w").write(";\n".join(fc))
    cmd = ["ffmpeg", "-y", "-v", "error"] + inputs + [
        "-filter_complex_script", script, "-map", "[final]",
        "-map", f"{2 * n}:a", "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-c:a", "aac", "-b:a", "96k", "-shortest",
        "-movflags", "+faststart", os.path.join(out, "reel.mp4")]
    print(f"== {slug}: {n} scenes, {final_dur:.1f}s")
    subprocess.run(cmd, check=True)
    print("   ->", os.path.join(out, "reel.mp4"))


if __name__ == "__main__":
    for slug in (sys.argv[1:] or list(ASSET)):
        render(slug)
