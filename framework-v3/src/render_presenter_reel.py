#!/usr/bin/env python3
"""Presenter split reel renderer: 상단 실제 화면 / 하단 진행자 반반.

manuscripts/reels/<slug>.json (layout=split_presenter) ->
produced/reels/<slug>-presenter/reel.mp4 (1080x1920)

슬롯 규칙 (gate.validate_clip_slots):
- presenter_clip 비면 C3 정지 이미지 팬/줌 모션 폴백 + 무음 자막.
  별도 TTS(voice-c4)를 얹지 않는다 — 립싱크가 깨지기 때문.
  토킹 클립이 들어오면 클립 자체 음성을 쓴다 (현재 샘플은 미해당).
- screen_clip 비면 fallback_visual 연출 시각화 + "실제 캡처 아님" 표기.
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from PIL import Image, ImageDraw, ImageFont, ImageFilter, ImageEnhance
from theme import THEMES
from gate import validate_clip_slots, _resolve

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT = os.path.join(ROOT, "fonts")
W, H, HALF, FPS, XFADE = 1080, 1920, 960, 30, 0.35


def font(weight, size):
    names = {"black": "Pretendard-Black.otf", "xbold": "Pretendard-ExtraBold.otf",
             "bold": "Pretendard-Bold.otf", "semi": "Pretendard-SemiBold.otf",
             "mono": "JetBrainsMono-Bold.ttf"}
    return ImageFont.truetype(os.path.join(FONT, names[weight]), size)


def crop_cover(path, w, h, focus=(0.5, 0.45), zoom=1.0):
    img = Image.open(path).convert("RGB")
    scale = max(w / img.width, h / img.height) * zoom
    img = img.resize((round(img.width * scale), round(img.height * scale)),
                     Image.LANCZOS)
    x = int((img.width - w) * focus[0]); y = int((img.height - h) * focus[1])
    return img.crop((x, y, x + w, y + h))


def presenter_still(path):
    """C3 1280x1920 -> 얼굴·어깨·마이크가 들어오는 1296x1152 (모션 여유 포함)."""
    img = Image.open(path).convert("RGB")
    crop = img.crop((0, 110, 1280, 110 + 1138))  # 1280x1138, 비율 1.125
    return crop.resize((1296, 1152), Image.LANCZOS)


def top_base(scene, t):
    """상단 절반 베이스: 폴백 이미지 다크 블러 배경 + 화면 카드 틀."""
    fb = _resolve(scene["screen_clip"].get("fallback_image"))
    bg = crop_cover(fb, W, HALF, (0.5, 0.4), 1.15).filter(
        ImageFilter.GaussianBlur(18))
    bg = ImageEnhance.Brightness(bg).enhance(0.42)
    img = bg.convert("RGBA")
    d = ImageDraw.Draw(img)
    vis = scene["screen_clip"].get("fallback_visual")
    if vis:
        card = [64, 168, W - 64, 168 + 640]
        d.rounded_rectangle(card, 36, fill=(16, 20, 28, 255),
                            outline=(255, 255, 255, 60), width=2)
        for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
            d.ellipse([card[0] + 36 + i * 46, card[1] + 34,
                       card[0] + 64 + i * 46, card[1] + 62], fill=c + (255,))
        d.text((card[0] + 196, card[1] + 30), vis["title"],
               font=font("semi", 38), fill=(200, 210, 225, 255))
        d.line([card[0] + 36, card[1] + 96, card[2] - 36, card[1] + 96],
               fill=(255, 255, 255, 45), width=2)
        if vis["type"] == "warning":
            cx, cy = W // 2, card[1] + 210
            d.ellipse([cx - 62, cy - 62, cx + 62, cy + 62],
                      outline=(255, 80, 80, 255), width=14)
            d.line([cx - 44, cy + 44, cx + 44, cy - 44],
                   fill=(255, 80, 80, 255), width=14)
        if vis["type"] == "browser":
            d.rounded_rectangle([card[0] + 36, card[1] + 124,
                                 card[2] - 36, card[1] + 196], 18,
                                fill=(38, 46, 60, 255))
            d.text((card[0] + 64, card[1] + 140), "allowlist site",
                   font=font("mono", 34), fill=(170, 185, 205, 255))
    return img


def top_lines(scene, t):
    """카드 안 줄들 — 줄마다 따로 페이드인 (타이핑/등장 연출)."""
    vis = scene["screen_clip"].get("fallback_visual")
    if not vis:
        return []
    out = []
    y0 = 168 + (330 if vis["type"] == "warning" else
                250 if vis["type"] == "browser" else 150)
    for i, line in enumerate(vis["lines"]):
        img = Image.new("RGBA", (W, HALF), (0, 0, 0, 0))
        d = ImageDraw.Draw(img)
        mono = not any("\uac00" <= c <= "\ud7a3" for c in line)
        f = font("mono" if mono else "xbold", 46 if mono else 56)
        color = (120, 255, 170, 255) if line.startswith("$") else \
            (255, 120, 120, 255) if vis["type"] == "warning" else \
            (240, 245, 255, 255)
        if vis["type"] == "cta":
            tw = d.textlength(line, font=f)
            d.rounded_rectangle([(W - tw) / 2 - 44, y0 + i * 130 - 18,
                                 (W + tw) / 2 + 44, y0 + i * 130 + 86], 28,
                                fill=t["accent"] + (255,) if i == 0
                                else (52, 62, 78, 255))
            d.text((W / 2, y0 + i * 130 + 34), line, font=f,
                   fill=t["on_accent"] + (255,) if i == 0
                   else (240, 245, 255, 255), anchor="mm")
        else:
            d.text((128, y0 + i * 104), line, font=f, fill=color)
        out.append(img)
    return out


def cursor_png():
    img = Image.new("RGBA", (72, 96), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.polygon([(8, 4), (8, 78), (30, 58), (44, 88), (58, 80), (44, 52),
               (68, 52)], fill=(255, 255, 255, 255),
              outline=(20, 24, 32, 255))
    return img


def overlay_png(scene, i, total, t, account):
    """전면 오버레이: 칩·표기·이음매 자막 알약."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    label = "@" + account
    f = font("bold", 38)
    tw = d.textlength(label, font=f)
    d.rounded_rectangle([44, 52, 44 + tw + 88, 52 + 68], 34,
                        fill=(255, 255, 255, 255))
    d.ellipse([70, 74, 94, 98], fill=t["accent"] + (255,))
    d.text((108, 64), label, font=f, fill=t["on_paper"] + (255,))
    # 표기는 9:16 안전영역 안쪽(상단 UI 위험 구간 회피): 상단 카드 하단 띠
    note = "AI 생성 인물 · 무음 자막"
    nf = font("bold", 32)
    nw = d.textlength(note, font=nf)
    d.rounded_rectangle([W - 100 - nw - 44, 724, W - 100, 724 + 62], 31,
                        fill=(0, 0, 0, 165))
    d.text((W - 100 - nw - 22, 737), note, font=nf, fill=(255, 255, 255, 240))
    d.text((100, 740), "연출 화면 · 실제 캡처 아님",
           font=font("semi", 30), fill=(255, 255, 255, 215))
    d.rounded_rectangle([W // 2 - 59, 724, W // 2 + 59, 724 + 60], 30,
                        fill=(10, 12, 18, 200))
    d.text((W // 2, 754), f"{i + 1} / {total}", font=font("semi", 34),
           fill=(255, 255, 255, 235), anchor="mm")
    # 이음매 자막 알약
    lines = [p.strip() for p in scene["subtitle"].split(" / ")]
    size = 74
    while size > 48 and max(d.textlength(l, font=font("xbold", size))
                             for l in lines) > W - 170:
        size -= 4
    f = font("xbold", size)
    lh = size * 1.28
    bw = max(d.textlength(l, font=f) for l in lines) + 96
    bh = lh * len(lines) + 52
    bx, by = (W - bw) / 2, HALF - bh / 2 + 26
    d.rounded_rectangle([bx, by, bx + bw, by + bh], 36, fill=(10, 12, 18, 232))
    d.rectangle([bx, by + 26, bx + 14, by + bh - 26], fill=t["accent"] + (255,))
    y = by + 26
    for line in lines:
        d.text((W / 2 + 8, y + lh / 2 - size * 0.06), line, font=f,
               fill=(255, 255, 255, 255), anchor="mm")
        y += lh
    return img


def parse_t(s):
    a, b = s.replace("s", "").split("-")
    return float(a), float(b)


def render(slug):
    doc = json.load(open(os.path.join(ROOT, "manuscripts/reels",
                                      slug + ".json")))
    if doc.get("layout") != "split_presenter":
        raise SystemExit(f"{slug}: layout이 split_presenter가 아님")
    errors, warnings = validate_clip_slots(doc, slug)
    for w in warnings:
        print("WARN:", w)
    if errors:
        for e in errors:
            print("ERROR:", e)
        raise SystemExit(2)
    account = doc["account"].lstrip("@")
    t = THEMES[account]
    out = os.path.join(ROOT, "produced/reels", slug + "-presenter")
    work = os.path.join(out, "_work")
    os.makedirs(work, exist_ok=True)
    scenes = doc["scenes"]
    durs = [parse_t(s["t"])[1] - parse_t(s["t"])[0] for s in scenes]
    pres_path = os.path.join(work, "presenter.jpg")
    presenter_still(_resolve(doc["presenter"]["image"])).save(
        pres_path, quality=92)
    cursor_path = os.path.join(work, "cursor.png")
    cursor_png().save(cursor_path)

    seg_files = []
    for i, scene in enumerate(scenes):
        dur, frames = durs[i], int(round(durs[i] * FPS))
        top_path = os.path.join(work, f"top-{i}.png")
        top_base(scene, t).save(top_path)
        line_paths = []
        for j, lp in enumerate(top_lines(scene, t)):
            p = os.path.join(work, f"line-{i}-{j}.png")
            lp.save(p); line_paths.append(p)
        ov_path = os.path.join(work, f"ov-{i}.png")
        overlay_png(scene, i, len(scenes), t, account).save(ov_path)
        inputs = ["-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.2f}",
                  "-i", top_path,
                  "-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.2f}",
                  "-i", pres_path,
                  "-loop", "1", "-framerate", str(FPS), "-t", f"{dur:.2f}",
                  "-i", ov_path]
        for p in line_paths:
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t",
                       f"{dur:.2f}", "-i", p]
        vis = scene["screen_clip"].get("fallback_visual") or {}
        use_cursor = vis.get("type") == "browser"
        if use_cursor:
            inputs += ["-loop", "1", "-framerate", str(FPS), "-t",
                       f"{dur:.2f}", "-i", cursor_path]
        fc = []
        # 상단: 아주 느린 줌인 (정지 카드 방지)
        fc.append(f"[0:v]scale=1188:1056,crop={W}:{HALF}:"
                  f"x='54-54*t/{dur:.2f}':y='48-48*t/{dur:.2f}',"
                  f"fps={FPS},format=yuv420p[top]")
        # 하단 진행자: 팬/줌 모션 스틸, 장면마다 방향 교대
        sgn = 1 if i % 2 == 0 else -1
        # crop 팬/밥: zoompan 대비 수십 배 빠르고 떨림 없음.
        # 1296x1152에서 1080x960을 오려 x ±58, y ±38 천천히 이동.
        fc.append(
            f"[1:v]crop={W}:{HALF}:"
            f"x='108+{sgn * 58}*sin(3.14159*t/{dur:.2f})':"
            f"y='96+38*sin(6.28318*t/{dur:.2f})',"
            f"fps={FPS},format=yuv420p[bot]")
        fc.append("[top][bot]vstack=inputs=2[stack]")
        cur = "stack"
        for j in range(len(line_paths)):
            st = 0.35 + j * 0.55
            fc.append(f"[{3 + j}:v]format=rgba,fade=t=in:st={st:.2f}:d=0.3:"
                      f"alpha=1[ln{j}]")
            fc.append(f"[{cur}][ln{j}]overlay=x=0:y=0[o{j}]")
            cur = f"o{j}"
        if use_cursor:
            ci = 3 + len(line_paths)
            fc.append(
                f"[{cur}][{ci}:v]overlay="
                f"x='240+520*min(1\\,max(0\\,(t-0.6)/1.6))':"
                f"y='640-260*min(1\\,max(0\\,(t-0.6)/1.6))':"
                f"enable='between(t,0.6,{dur:.2f})'[cur1]")
            cur = "cur1"
        fc.append(f"[2:v]format=rgba,fade=t=in:st=0:d=0.25:alpha=1[ov]")
        fc.append(f"[{cur}][ov]overlay=x=0:y=0[seg]")
        seg = os.path.join(work, f"seg-{i}.mp4")
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error"] + inputs +
            ["-filter_complex", ";".join(fc), "-map", "[seg]",
             "-c:v", "libx264", "-preset", "veryfast", "-crf", "19",
             "-pix_fmt", "yuv420p", "-r", str(FPS), seg], check=True)
        seg_files.append(seg)
        print(f"  scene {i+1}/{len(scenes)} {dur:.0f}s")

    inputs = []
    for s in seg_files:
        inputs += ["-i", s]
    final_dur = sum(durs) - XFADE * (len(durs) - 1)
    inputs += ["-f", "lavfi", "-t", f"{final_dur:.2f}",
               "-i", "anullsrc=channel_layout=stereo:sample_rate=44100"]
    fc, cur, offset = [], "0:v", 0.0
    for i in range(1, len(seg_files)):
        offset += durs[i - 1] - XFADE
        fc.append(f"[{cur}][{i}:v]xfade=transition=fade:duration={XFADE}:"
                  f"offset={offset:.2f}[x{i}]")
        cur = f"x{i}"
    accent_hex = "%02x%02x%02x" % t["accent"]
    fc.append(f"[{cur}]drawbox=x=0:y=0:w='iw*t/{final_dur:.2f}':h=12:"
              f"color=0x{accent_hex}@0.95:t=fill[final]")
    reel = os.path.join(out, "reel.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-v", "error"] + inputs +
        ["-filter_complex", ";".join(fc), "-map", "[final]",
         "-map", f"{len(seg_files)}:a", "-c:v", "libx264",
         "-preset", "veryfast", "-crf", "19", "-pix_fmt", "yuv420p",
         "-r", str(FPS), "-c:a", "aac", "-b:a", "96k", "-shortest",
         "-movflags", "+faststart", reel], check=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-ss", "1.2", "-i", reel,
                    "-frames:v", "1", "-q:v", "3",
                    os.path.join(out, "cover.jpg")], check=True)
    caption = doc["caption"]
    if "AI 생성" not in caption:
        caption += ("\n\n※ 진행자는 AI 생성 인물이며 음성 없이 자막으로 "
                    "전달됩니다. 상단 화면은 연출 시각화로 실제 캡처가 "
                    "아닙니다.")
    open(os.path.join(out, "caption.txt"), "w").write(caption)
    json.dump(doc, open(os.path.join(out, "manuscript.json"), "w"),
              ensure_ascii=False, indent=1)
    print(f"== {slug}-presenter: {len(scenes)} scenes, {final_dur:.1f}s -> {reel}")


if __name__ == "__main__":
    for slug in (sys.argv[1:] or ["01-molmoweb2"]):
        render(slug)
