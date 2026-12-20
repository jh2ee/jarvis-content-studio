"""layouts — the 7 slide layout types of framework-v3.

Grammar (from reference-analysis.md, the only v2 input kept):
full-bleed surface on every slide, headline 2 lines max sitting ON the
surface, exactly one keyword chunk inverted, a number as the hook,
no body copy on covers, account chip top-left, comment-keyword CTA.
Empty-margin structure is impossible here by construction: every layout
partitions the full 1080x1350 canvas into filled bands/rows/columns.
"""
import os
from PIL import Image, ImageDraw, ImageEnhance
from textkit import (G, W, H, SS, font, text_w, parse_markup, runs_w,
                     fit_size, fit_lines, wrap, load_cover)

M = 56  # side margin


# ---------- shared pieces ----------

def chip(g, t, account, x=M, y=44, dark=False):
    label = "@" + account
    tw = text_w(label, "bold", 38)
    w = tw + 30 + 26 + 18
    fill = t["on_accent"] if dark else (255, 255, 255)
    fg = t["accent"] if dark else t["on_paper"]
    g.rrect(x, y, w, 66, 33, fill=fill)
    g.ellipse(x + 24, y + 22, 22, 22, fill=t["accent"] if not dark else t["fg"])
    g.text(x + 58, y + 11, label, "bold", 38, fg)
    return w


def badge(g, t, text, y=40, fill=None, fg=(255, 255, 255), angle=-3):
    fill = fill or t["danger"]
    tw = text_w(text, "xbold", 46)
    w, h = int(tw + 68), 78
    ov = Image.new("RGBA", (w * SS + 80, h * SS + 80), (0, 0, 0, 0))
    od = ImageDraw.Draw(ov)
    od.rounded_rectangle([40, 40, 40 + w * SS, 40 + h * SS],
                         radius=20 * SS, fill=fill + (255,))
    od.text((40 + w * SS / 2, 40 + h * SS / 2 - 4 * SS), text,
            font=font("xbold", 46), fill=fg + (255,), anchor="mm")
    ov = ov.rotate(angle, resample=Image.BICUBIC, expand=True)
    g.img.paste(ov, (int((W - M) * SS - ov.width), int(y * SS - 20)), ov)
    g.d = ImageDraw.Draw(g.img, "RGBA")


def page_mark(g, t, idx, total, color=None):
    g.text(W - M, 54, f"{idx} / {total}", "semi", 36,
           color or t["muted"], anchor="ra")


def tag_pill(g, t, text, x, y, fg=None, outline=None):
    tw = text_w(text, "bold", 40)
    g.rrect(x, y, tw + 56, 68, 34, fill=(0, 0, 0, 175), outline=outline or t["accent"], width=3)
    g.text(x + 28, y + 11, text, "bold", 40, fg or t["accent"])
    return 68


def headline(g, t, lines, x, y_bottom, max_w, start=124, align="left",
             invert=True, shadow=True):
    """2-line cover headline; returns top y of the block."""
    size = fit_lines(lines, "xbold", max_w, start, floor=72)
    lh = size * 1.20
    y = y_bottom - lh * len(lines)
    styles = {
        "plain": (t["fg"], None),
        "key": (t["on_accent"], t["accent"]) if invert else (t["accent"], None),
        "strike": (t["muted"], None),
        "strike_line": t["danger"],
    }
    for i, line in enumerate(lines):
        segs = parse_markup(line)
        ly = y + i * lh
        if shadow:
            sh = {k: ((0, 0, 0, 170), None) for k in styles}
            sh["strike_line"] = (0, 0, 0, 170)
            g.runs(x + (0 if align == "left" else 0), ly + 6, segs,
                   "xbold", size, sh, align=align)
        g.runs(x, ly, segs, "xbold", size, styles, align=align)
    return y


def header(g, t, title_lines, idx, total, start=92, max_w=None):
    """Inner-slide header band: accent bar + title. Returns band bottom."""
    g.rect(M, 62, 76, 15, t["accent"])
    page_mark(g, t, idx, total)
    size = fit_lines(title_lines, "xbold", max_w or (W - M * 2), start,
                     floor=56)
    lh = size * 1.20
    styles = {"plain": (t["fg"], None), "key": (t["on_accent"], t["accent"]),
              "strike": (t["muted"], None), "strike_line": t["danger"]}
    for i, line in enumerate(title_lines):
        g.runs(M, 104 + i * lh, parse_markup(line), "xbold", size, styles)
    return 104 + lh * len(title_lines) + 46


def img_path(slide, base):
    p = slide.get("image")
    return os.path.join(base, p) if p else None


# ---------- subject-image helpers (lee 지시: 모든 장면에 주제 대상 이미지) ----------
# 타이포 전용 장면 금지. 내지 레이아웃도 이미지 밴드/배경/스트립/행 슬롯 중
# 하나로 주제 대상 실물을 반드시 화면에 넣는다. 게이트는 render.py가 강제.

def paste_subject(g, s, base, x, y, w, h, focus=None, zoom=None):
    p = img_path(s, base)
    if not p:
        return False
    g.paste(load_cover(p, w, h,
                       tuple(focus or s.get("image_focus", (0.5, 0.5))),
                       zoom=zoom or s.get("image_zoom", 1.0)), x, y)
    return True


def paste_capture_panel(g, t, s, base, x, y, w, h):
    """실제 캡처 패널: 원본 비율 유지(contain), 크롭·스크림·오버레이 없음.

    생성 이미지는 배경/밴드로 묻어도 되지만 캡처는 증거라 숫자가 읽혀야
    한다. 하단 64px는 캡션 스트립(실제 캡처 표기 + 출처)으로 예약하고
    이미지 영역과 겹치지 않는다."""
    p = img_path(s, base)
    if not p:
        return False
    cap_h = 64
    g.rrect(x, y, w, h, 24, fill=(10, 12, 16), outline=t["accent"], width=4)
    img = Image.open(p).convert("RGB")
    iw, ih = w - 24, h - cap_h - 24
    scale = min(iw / img.width, ih / img.height)
    img = img.resize((max(1, round(img.width * scale * SS)),
                      max(1, round(img.height * scale * SS))),
                     Image.LANCZOS)
    g.paste(img, x + (w - img.width / SS) / 2, y + 12 + (ih - img.height / SS) / 2)
    # 캡션 스트립: 실제 캡처임을 장 안에서 명시 (AI 표기와 반대 방향)
    g.rect(x + 4, y + h - cap_h, w - 8, cap_h - 4, t["accent"])
    label = "실제 캡처"
    g.rrect(x + 20, y + h - cap_h + 12, text_w(label, "xbold", 34) + 36, 42,
            21, fill=(0, 0, 0))
    g.text(x + 38, y + h - cap_h + 16, label, "xbold", 34, (255, 255, 255))
    cap = s.get("capture_caption") or ""
    if cap:
        csize = 34
        avail = w - text_w(label, "xbold", 34) - 110
        if avail < 220 and "·" in cap:
            # 좁은 패널(steps 우측 열): 칩이 이미 '실제 캡처'라 날짜만 남긴다
            cap = cap.rsplit("·", 1)[-1].strip()
        while csize > 24 and text_w(cap, "bold", csize) > avail:
            csize -= 2
        while cap and text_w(cap, "bold", csize) > avail:
            cap = cap[:-2].rstrip() + "…" if len(cap) > 2 else ""
        g.text(x + 74 + text_w(label, "xbold", 34), y + h - cap_h + 14,
               cap, "bold", csize, t["on_accent"])
    return True


def title_on_image(g, t, title_lines, idx, total, band_h, account=None):
    """Title block sitting on the bottom of an image band."""
    g.scrim(max(0, band_h - 320), band_h, max_alpha=242)
    g.scrim(0, 170, max_alpha=150, flip=True)
    if account:
        chip(g, t, account)
    page_mark(g, t, idx, total, color=(255, 255, 255))
    size = fit_lines(title_lines, "xbold", W - M * 2, 88, floor=54)
    lh = size * 1.20
    y = band_h - 44 - lh * len(title_lines)
    g.rect(M, y - 34, 76, 15, t["accent"])
    styles = {"plain": ((255, 255, 255), None),
              "key": (t["on_accent"], t["accent"]),
              "strike": (t["muted"], None), "strike_line": t["danger"]}
    for i, line in enumerate(title_lines):
        g.runs(M, y + i * lh, parse_markup(line), "xbold", size, styles)
    return band_h


# ---------- 1. cover_photo ----------

def cover_photo(s, t, account, idx, total, base):
    g = G(t["bg"])
    p = img_path(s, base)
    if p:
        g.paste(load_cover(p, W, H, tuple(s.get("image_focus", (0.5, 0.5))),
                           zoom=s.get("image_zoom", 1.0)), 0, 0)
    else:
        # No photo asset: fill the frame with a dense number field +
        # bar silhouette instead of leaving a void. Still a graphic
        # surface, never an empty card.
        g.pattern_text(s.get("pattern", "₩"), "black", 230,
                       t["accent"] + (30,), angle=-6)
        bars = [0.42, 0.58, 0.5, 0.72, 0.64, 0.9, 0.8, 1.0]
        bw = W / len(bars)
        for i, frac in enumerate(bars):
            bh = 620 * frac
            g.rect(i * bw + 10, H - bh, bw - 20, bh, t["surface2"] + (200,))
    g.scrim(480, H, max_alpha=244)
    g.scrim(0, 280, max_alpha=150, flip=True)
    chip(g, t, account)
    if s.get("badge"):
        badge(g, t, s["badge"])
    top = headline(g, t, s["headline"], M, H - 128, W - M * 2, start=126)
    if s.get("tag"):
        tag_pill(g, t, s["tag"], M, top - 104)
    g.text(W - M, H - 84, "밀어서 보기 ›", "semi", 38, t["muted"],
           anchor="ra")
    return g.finish()


# ---------- 2. cover_terminal ----------

def _term_w(text, size):
    total = 0
    for ch in text:
        if ch == " ":
            total += size * 0.38
        else:
            w = "semi" if "\uac00" <= ch <= "\ud7a3" else "mono"
            total += text_w(ch, w, size)
    return total


def _term_line(g, x, y, text, size, color, bold=False):
    cx, buf, buf_hangul = x, "", None

    def flush():
        nonlocal cx, buf
        if not buf:
            return
        w = "semi" if buf_hangul else ("mono-bold" if bold else "mono")
        g.text(cx, y, buf, w, size, color)
        cx += sum(text_w(c, "semi" if buf_hangul else "mono", size)
                  for c in buf)
        buf = ""

    for ch in text:
        if ch == " ":
            flush()
            cx += size * 0.38
            buf_hangul = None
            continue
        hangul = "\uac00" <= ch <= "\ud7a3"
        if buf_hangul is None or hangul == buf_hangul:
            buf += ch
            buf_hangul = hangul
        else:
            flush()
            buf, buf_hangul = ch, hangul
    flush()
    return cx


def cover_terminal(s, t, account, idx, total, base):
    g = G(t["bg"])
    p = img_path(s, base)
    if p:
        photo = load_cover(p, W, H, tuple(s.get("image_focus", (0.5, 0.4))),
                           zoom=s.get("image_zoom", 1.0))
        photo = ImageEnhance.Brightness(photo).enhance(0.78)
        g.paste(photo, 0, 0)
    else:
        g.pattern_text(s.get("pattern", "</>"), "mono-bold", 150,
                       t["accent"] + (22,), angle=-6)
    chip(g, t, account)
    if s.get("badge"):
        badge(g, t, s["badge"], fill=t["accent"], fg=t["on_accent"])

    lines = s["lines"]
    size = 44
    while size > 28 and max(_term_w(l["text"], size) for l in lines) > 880:
        size -= 2
    lh = size * 1.62
    panel_x, panel_y, panel_w = 40, 150, W - 80
    panel_h = 96 + lh * len(lines) + (lh if s.get("cursor", True) else 40) + 36
    g.rrect(panel_x, panel_y, panel_w, panel_h, 30,
            fill=(8, 12, 8, 230), outline=t["surface2"], width=2)
    for i, c in enumerate([(255, 95, 86), (255, 189, 46), (39, 201, 63)]):
        g.ellipse(panel_x + 36 + i * 44, panel_y + 30, 24, 24, fill=c)
    g.text(panel_x + 190, panel_y + 24, s.get("window_title", "terminal"),
           "mono", 32, t["muted"])
    g.line([(panel_x, panel_y + 84), (panel_x + panel_w, panel_y + 84)],
           t["surface2"], width=2)
    y = panel_y + 116
    for l in lines:
        kind = l.get("kind", "out")
        if kind == "cmd":
            g.rrect(panel_x + 24, y - 8, panel_w - 48, lh - 6, 14,
                    fill=t["surface2"] + (255,))
            px, py = panel_x + 52, y + size * 0.18
            g.line([(px, py), (px + size * 0.42, py + size * 0.34),
                    (px, py + size * 0.68)], t["accent"], width=8)
            _term_line(g, panel_x + 48 + size * 0.95, y, l["text"],
                       size, t["fg"], bold=True)
        elif kind == "ok":
            px, py = panel_x + 50, y + size * 0.42
            g.line([(px, py), (px + size * 0.30, py + size * 0.34),
                    (px + size * 0.78, py - size * 0.40)], t["accent"],
                   width=8)
            _term_line(g, panel_x + 48 + size * 1.15, y, l["text"], size,
                       t["accent"])
        elif kind == "dim":
            _term_line(g, panel_x + 48, y, l["text"], size, (120, 128, 118))
        else:
            _term_line(g, panel_x + 48, y, l["text"], size, t["muted"])
        y += lh
    if s.get("cursor", True):
        g.rect(panel_x + 48, y + 4, size * 0.62, size * 1.05, t["accent"])

    # headline banner bolted to the bottom edge
    hl = s["headline"]
    hsize = fit_lines(hl, "xbold", W - M * 2, 108, floor=64)
    banner_h = 64 + hsize * 1.20 * len(hl) + 56
    by = H - banner_h
    g.rect(0, by, W, banner_h, t["accent"])
    styles = {"plain": (t["on_accent"], None),
              "key": (t["accent"], t["on_accent"]),
              "strike": (t["on_accent"], None), "strike_line": t["danger"]}
    for i, line in enumerate(hl):
        g.runs(M, by + 52 + i * hsize * 1.20, parse_markup(line),
               "xbold", hsize, styles)
    return g.finish()


# ---------- 3. compare ----------

def _compare_col(g, t, col, x, y, w, h, dark_side):
    if dark_side:
        g.rect(x, y, w, h, t["surface2"])
        fg, sub, val = t["fg"], t["muted"], t["accent"]
        pill_bg, pill_fg = t["accent"], t["on_accent"]
    else:
        g.rect(x, y, w, h, t["paper"])
        fg, sub, val = t["on_paper"], t["muted_paper"], t["muted_paper"]
        pill_bg, pill_fg = t["on_paper"], t["paper"]
    pad = 44
    compact = h < 760
    very = h < 560
    tw = text_w(col["label"], "bold", 44)
    g.rrect(x + pad, y + (24 if very else 34 if compact else 48), tw + 56, 74, 37,
            fill=pill_bg)
    g.text(x + pad + 28, y + (36 if very else 46 if compact else 60), col["label"], "bold",
           44, pill_fg)
    vtop = y + (112 if very else 128 if compact else 160)
    vsize = fit_size(parse_markup(col["value"]), "black", w - pad * 2,
                     84 if very else 104 if compact else 132, floor=56)
    g.runs(x + pad, vtop, parse_markup(col["value"]), "black", vsize,
           {"plain": (val, None), "key": (val, None),
            "strike": (sub, None), "strike_line": t["danger"]})
    ry = vtop + vsize * 1.28 + (10 if very else 18 if compact else 30)
    for row in col.get("rows", []):
        segs = parse_markup(row)
        rsize = fit_size(segs, "bold", w - pad * 2 - 36,
                         42 if very else 48 if compact else 54, floor=34)
        g.ellipse(x + pad, ry + rsize * 0.34, 16, 16,
                  fill=t["accent"] if dark_side else t["danger"])
        g.runs(x + pad + 36, ry, segs, "bold", rsize,
               {"plain": (fg, None), "key": (t["on_accent"], t["accent"]),
                "strike": (sub, None), "strike_line": t["danger"]})
        ry += rsize * 1.30 + (22 if very else 34)
    # verdict mark watermark, bottom of column
    mx, my, ms = x + w / 2, y + h - 130, 74
    if dark_side:
        g.line([(mx - ms, my), (mx - ms * 0.25, my + ms * 0.8),
                (mx + ms, my - ms * 0.85)], t["accent"] + (90,), width=30)
    else:
        g.line([(mx - ms * 0.7, my - ms * 0.7), (mx + ms * 0.7, my + ms * 0.7)],
               t["danger"] + (80,), width=30)
        g.line([(mx + ms * 0.7, my - ms * 0.7), (mx - ms * 0.7, my + ms * 0.7)],
               t["danger"] + (80,), width=30)


def compare(s, t, account, idx, total, base):
    g = G(t["bg"])
    if s.get("capture_panel") and s.get("image"):
        # 캡처는 제목 오버레이 밴드가 아니라 증거 패널로 (가로 캡처 전제)
        top = header(g, t, s["title"], idx, total, start=72)
        paste_capture_panel(g, t, s, base, M, top, W - M * 2, 336)
        top = top + 358
    elif s.get("image"):
        # 상단 이미지 밴드(주제 대상 실물) + 제목 오버레이, 아래 비교 열
        band_h = 442
        paste_subject(g, s, base, 0, 0, W, band_h)
        top = title_on_image(g, t, s["title"], idx, total, band_h,
                             account=account)
    else:
        top = header(g, t, s["title"], idx, total)
    verdict_h = 188
    cols_y, cols_h = top, H - verdict_h - top
    half = W // 2
    _compare_col(g, t, s["left"], 0, cols_y, half, cols_h, dark_side=False)
    _compare_col(g, t, s["right"], half, cols_y, W - half, cols_h,
                 dark_side=True)
    cy = cols_y + cols_h - 208
    g.ellipse(W / 2 - 57, cy - 57, 114, 114, fill=(255, 255, 255))
    g.text(W / 2, cy - 5, "VS", "black", 48, t["on_paper"], anchor="mm")
    g.rect(0, H - verdict_h, W, verdict_h, t["accent"])
    vsize = fit_size(parse_markup(s["verdict"]), "xbold", W - M * 2, 68,
                     floor=44)
    vlines = [s["verdict"]] if vsize >= 50 else \
        wrap(s["verdict"], "xbold", vsize, W - M * 2)
    vy = H - verdict_h + (verdict_h - len(vlines) * vsize * 1.22) / 2 - 6
    for i, line in enumerate(vlines[:2]):
        g.runs(M, vy + i * vsize * 1.22, parse_markup(line), "xbold", vsize,
               {"plain": (t["on_accent"], None),
                "key": (t["accent"], t["on_accent"]),
                "strike": (t["on_accent"], None),
                "strike_line": t["danger"]})
    return g.finish()


# ---------- 4. calc ----------

def _calc_capture(s, t, account, idx, total, base):
    """calc + 실제 캡처: 캡처를 풀블리드 배경으로 묻지 않는다.
    제목 -> 식/결과 한 줄 -> 캡처 패널(증거) -> 바 2열 그리드 -> 노트."""
    g = G(t["bg"])
    top = header(g, t, s["title"], idx, total, start=80)
    y = top + 2
    # 식과 결과는 한 줄에 욱여넣지 않는다 (겹침 slop 방지: 2줄 스택)
    fsize = fit_size(parse_markup(s["formula"]), "semi", W - M * 2, 54,
                     floor=40)
    g.runs(M, y, parse_markup(s["formula"]), "semi", fsize,
           {"plain": (t["muted"], None), "key": (t["fg"], None),
            "strike": (t["muted"], None), "strike_line": t["danger"]})
    rsize = fit_size(parse_markup(s["result"]), "black", W - M * 2, 96,
                     floor=64)
    g.runs(M, y + fsize + 14, parse_markup(s["result"]), "black", rsize,
           {"plain": (t["accent"], None),
            "key": (t["on_accent"], t["accent"]),
            "strike": (t["muted"], None), "strike_line": t["danger"]})
    y += fsize + 14 + rsize + 26
    panel_h = 452
    paste_capture_panel(g, t, s, base, M, y, W - M * 2, panel_h)
    y += panel_h + 30
    bars = s["bars"]
    vmax = max(b["value"] for b in bars)
    col_w = (W - M * 2 - 36) / 2
    rows = (len(bars) + 1) // 2
    note_h = 118 if s.get("note") else 40
    row_h = (H - note_h - y) / rows
    for i, b in enumerate(bars):
        bx = M + (i % 2) * (col_w + 36)
        by = y + (i // 2) * row_h
        g.text(bx, by, b["label"], "semi", 42, t["muted"])
        dsize = 50
        while dsize > 34 and text_w(b["display"], "xbold", dsize) + \
                text_w(b["label"], "semi", 42) + 20 > col_w:
            dsize -= 2
        g.text(bx + col_w, by - 6, b["display"], "xbold", dsize, t["fg"],
               anchor="ra")
        g.rrect(bx, by + 62, col_w, 44, 14, fill=t["surface"])
        g.rrect(bx, by + 62, max(48, col_w * b["value"] / vmax), 44, 14,
                fill=t["accent"] if b["value"] == vmax
                else t["muted"] + (150,))
    if s.get("note"):
        nsize = 36
        while nsize > 28 and len(wrap(s["note"], "medium", nsize,
                                       W - M * 2)) > 2:
            nsize -= 2
        for i, line in enumerate(wrap(s["note"], "medium", nsize,
                                      W - M * 2)[:2]):
            g.text(M, H - 104 + i * (nsize + 12), line, "medium", nsize,
                   t["muted"])
    return g.finish()


def calc(s, t, account, idx, total, base):
    if s.get("capture_panel") and s.get("image"):
        return _calc_capture(s, t, account, idx, total, base)
    g = G(t["bg"])
    if s.get("image"):
        # 주제 대상 이미지 풀블리드 배경 + 다크 오버레이 위에 계산식/바
        paste_subject(g, s, base, 0, 0, W, H)
        g.rect(0, 0, W, H, t["bg"] + (168,))
        g.scrim(560, H, max_alpha=196)
        g.scrim(0, 240, max_alpha=130, flip=True)
    else:
        g.pattern_text(s.get("pattern", "%"), "black", 280,
                       t["accent"] + (16,), angle=-8)
    top = header(g, t, s["title"], idx, total)
    y = top + 26
    many = len(s["bars"]) >= 4
    fsize = fit_size(parse_markup(s["formula"]), "semi", W - M * 2,
                     84 if many else 100, floor=52)
    g.runs(M, y, parse_markup(s["formula"]), "semi", fsize,
           {"plain": (t["muted"], None), "key": (t["fg"], None),
            "strike": (t["muted"], None), "strike_line": t["danger"]})
    y += fsize * 1.30
    rsize = fit_size(parse_markup(s["result"]), "black", W - M * 2,
                     158 if many else 208, floor=84)
    g.runs(M, y, parse_markup(s["result"]), "black", rsize,
           {"plain": (t["accent"], None),
            "key": (t["on_accent"], t["accent"]),
            "strike": (t["muted"], None), "strike_line": t["danger"]})
    y += rsize * 1.32 + 30
    bars = s["bars"]
    note_h = 150 if s.get("note") else 60
    area_h = H - note_h - y
    block_h = area_h / len(bars)
    vmax = max(b["value"] for b in bars)
    for i, b in enumerate(bars):
        by = y + i * block_h
        g.text(M, by, b["label"], "semi", 48, t["muted"])
        g.text(W - M, by - 8, b["display"], "xbold", 60, t["fg"],
               anchor="ra")
        track_y = by + 76
        track_h = min(104, max(40, block_h - 92))
        g.rrect(M, track_y, W - M * 2, track_h, 18, fill=t["surface"])
        fill = t["accent"] if b["value"] == vmax else t["muted"] + (150,)
        g.rrect(M, track_y, max(60, (W - M * 2) * b["value"] / vmax),
                track_h, 18, fill=fill)
    if s.get("note"):
        nsize = 40
        while nsize > 30 and len(wrap(s["note"], "medium", nsize,
                                       W - M * 2)) > 2:
            nsize -= 2
        nlines = wrap(s["note"], "medium", nsize, W - M * 2)
        for i, line in enumerate(nlines[:2]):
            g.text(M, H - 132 + i * (nsize + 14), line, "medium", nsize,
                   t["muted"])
    return g.finish()


# ---------- 5. steps ----------

def steps(s, t, account, idx, total, base):
    g = G(t["bg"])
    capture = bool(s.get("capture_panel") and s.get("image"))
    cap_w = 404  # 우측 캡처 열 (세로 폰 캡처 전제, 원본 비율 유지)
    top = header(g, t, s["title"], idx, total,
                 max_w=(W - (cap_w if capture else 330) - M * 2)
                 if s.get("image") else None)
    if capture:
        # 행별 크롭 조각으로 찢지 않고 캡처 전체를 한 패널로 보여준다.
        # 패널 높이는 캡처 비율에 맞춰 검은 여백을 줄인다.
        with Image.open(img_path(s, base)) as im:
            panel_h = min(H - 168, cap_w * im.height / im.width + 88)
        paste_capture_panel(g, t, s, base, W - cap_w - 24,
                            120 + (H - 168 - panel_h) / 2, cap_w, panel_h)
    elif s.get("image"):
        # 우측 이미지 열이 헤더까지 이어져 장면 전체에 실물이 깔린다
        paste_subject(g, s, base, W - 330, 0, 330, top,
                      focus=(0.5, 0.22), zoom=2.0)
        g.rect(W - 330, 0, 8, top, t["accent"])
        page_mark(g, t, idx, total, color=(255, 255, 255))
    items = s["items"]
    row_h = (H - top) / len(items)
    row_w = (W - cap_w - 48) if capture else W
    for i, item in enumerate(items):
        y = top + i * row_h
        if i % 2 == 1:
            g.rect(0, y, row_w, row_h, t["surface"])
        if i > 0:
            g.line([(0, y), (row_w, y)], t["surface2"], width=3)
        text_right = (W - cap_w - 72) if capture else W - M
        # 행마다 주제 대상 이미지: item 이미지 우선, 없으면 슬라이드 이미지를
        # 행마다 다른 초점/줌으로 크롭해 실물 슬롯을 채운다.
        # 캡처 패널 모드에서는 행 이미지를 쓰지 않는다 (캡처가 증거 전체).
        item_img = None if capture else (item.get("image") or s.get("image"))
        if item_img:
            iw = 330
            p = os.path.join(base, item_img)
            foci = [(0.28, 0.26), (0.72, 0.30), (0.30, 0.72), (0.72, 0.74),
                    (0.5, 0.5), (0.5, 0.28)]
            focus = tuple(item.get("image_focus") or foci[i % len(foci)])
            zoom = item.get("image_zoom") or s.get("image_zoom") or 2.3
            g.paste(load_cover(p, iw, row_h, focus, zoom=zoom), W - iw, y)
            g.rect(W - iw, y, 8, row_h, t["accent"])
            text_right = W - iw - 36
        num_color = t["danger"] if (s.get("danger_last")
                                    and i == len(items) - 1) else t["accent"]
        if not item_img and not capture:
            row_bg = t["surface"] if i % 2 == 1 else t["bg"]
            ghost = tuple(int(a * 0.17 + b * 0.83)
                          for a, b in zip(t["accent"], row_bg))
            gsize = row_h * 0.94
            g.text(W - 18, y + row_h / 2 - gsize * 0.60, str(i + 1),
                   "black", gsize, ghost, anchor="ra")
        nsize = min(216, row_h * 0.66)
        g.text(40, y + row_h / 2 - nsize * 0.58, str(i + 1), "black",
               nsize, num_color)
        tx = 262
        max_w = text_right - tx
        tsize = 54 if capture else (60 if item_img else 76)
        ssize = 38 if capture else (40 if item_img else 47)
        tlines = wrap(item["title"], "xbold", tsize, max_w)[:2]
        slines = wrap(item.get("sub", ""), "medium", ssize, max_w)[:2] \
            if item.get("sub") else []
        block_h = (len(tlines) * (tsize + 16) +
                   (len(slines) * (ssize + 15) + 16 if slines else 0))
        ty = y + (row_h - block_h) / 2
        for line in tlines:
            g.runs(tx, ty, parse_markup(line), "xbold", tsize,
                   {"plain": (t["fg"], None),
                    "key": (t["on_accent"], t["accent"]),
                    "strike": (t["muted"], None),
                    "strike_line": t["danger"]})
            ty += tsize + 16
        ty += 16
        for line in slines:
            g.text(tx, ty, line, "medium", ssize, t["muted"])
            ty += ssize + 15
    return g.finish()


# ---------- 6. check ----------

def check(s, t, account, idx, total, base):
    g = G(t["bg"])
    note_h = 140 if s.get("note") else 0
    # 오른쪽 세로 이미지 스트립(주제 대상 실물) + 왼쪽 체크 행
    strip_w = 324 if s.get("image") else 0
    if strip_w:
        paste_subject(g, s, base, W - strip_w, 0, strip_w, H - note_h)
        g.rect(W - strip_w, 0, 8, H - note_h, t["accent"])
        g.scrim(0, 200, max_alpha=120, flip=True)
    top = header(g, t, s["title"], idx, total,
                 max_w=(W - strip_w - M * 2) if strip_w else None)
    items = s["items"]
    row_h = (H - note_h - top) / len(items)
    content_w = W - strip_w
    for i, item in enumerate(items):
        y = top + i * row_h
        if i % 2 == 1:
            g.rect(0, y, content_w, row_h, t["surface"])
        if i > 0:
            g.line([(0, y), (content_w, y)], t["surface2"], width=3)
        mark = item.get("mark", "check")
        box = 92
        bx, by = M, y + (row_h - box) / 2
        border = t["danger"] if mark == "warn" else t["accent"]
        g.rrect(bx, by, box, box, 22, outline=border, width=8)
        if mark == "check":
            g.line([(bx + 20, by + 48), (bx + 40, by + 68),
                    (bx + 74, by + 26)], t["accent"], width=13)
        elif mark == "warn":
            g.text(bx + box / 2, by + box / 2 - 4, "!", "black", 62,
                   t["danger"], anchor="mm")
        tx = M + box + 40
        max_w = content_w - 40 - tx
        tsize = 56 if strip_w else 64
        ssize = 39 if strip_w else 43
        tlines = wrap(item["title"], "xbold", tsize, max_w)[:2]
        slines = wrap(item.get("sub", ""), "medium", ssize, max_w)[:2] \
            if item.get("sub") else []
        block_h = len(tlines) * (tsize+14) + (len(slines) * (ssize+13) + 12 if slines else 0)
        ty = y + (row_h - block_h) / 2
        for line in tlines:
            g.runs(tx, ty, parse_markup(line), "xbold", tsize,
                   {"plain": (t["fg"], None),
                    "key": (t["on_accent"], t["accent"]),
                    "strike": (t["muted"], None),
                    "strike_line": t["danger"]})
            ty += tsize + 14
        ty += 12
        for line in slines:
            g.text(tx, ty, line, "medium", ssize, t["muted"])
            ty += ssize + 13
    if s.get("note"):
        g.rect(0, H - note_h, W, note_h, t["accent"])
        nsize = fit_size(parse_markup(s["note"]), "xbold", W - M * 2, 54,
                         floor=36)
        g.text(W / 2, H - note_h / 2 - 4, s["note"], "xbold", nsize,
               t["on_accent"], anchor="mm")
    return g.finish()


# ---------- 7. cta ----------

def cta(s, t, account, idx, total, base):
    has_img = bool(s.get("image"))
    g = G(t["bg"] if has_img else t["accent"])
    if has_img:
        # 주제 대상 이미지 풀블리드 + 스크림, 키워드는 액센트 블록으로 반전
        paste_subject(g, s, base, 0, 0, W, H)
        g.rect(0, 0, W, H, (0, 0, 0, 118))
        g.scrim(420, H, max_alpha=228)
        g.scrim(0, 220, max_alpha=150, flip=True)
    else:
        g.pattern_text(s["keyword"], "black", 250, t["on_accent"] + (26,),
                       angle=-6)
    fg = (255, 255, 255) if has_img else t["on_accent"]
    chip(g, t, account, dark=not has_img)
    page_mark(g, t, idx, total, color=fg)
    g.text(W / 2, 236, s.get("pre", "댓글에"), "xbold", 66, fg,
           anchor="ma")
    kw = s["keyword"]
    ksize = fit_size([(kw, "plain")], "black", 820, 296, floor=120)
    bw = text_w(kw, "black", ksize) + 150
    bh = ksize * 1.36
    bx, by = (W - bw) / 2, 348
    g.rrect(bx, by, bw, bh, 40,
            fill=t["accent"] if has_img else t["on_accent"])
    g.text(W / 2, by + bh / 2 - ksize * 0.06, kw, "black", ksize,
           t["on_accent"] if has_img else t["accent"], anchor="mm")
    y = by + bh + 52
    for line in wrap(s["post"], "semi", 58, W - M * 2)[:2]:
        g.text(W / 2, y, line, "semi", 58, fg, anchor="ma")
        y += 76
    y += 30
    g.line([(W / 2 - 70, y), (W / 2 + 70, y)], fg, width=6)
    y += 48
    pills = [("저장해두기", "bookmark"), ("친구에게 보내기", "share")]
    widths = [text_w(p[0], "bold", 48) + 150 for p in pills]
    x = (W - sum(widths) - 28) / 2
    for (label, icon), pw in zip(pills, widths):
        g.rrect(x, y, pw, 100, 50, outline=fg, width=5)
        ix, iy = x + 44, y + 28
        if icon == "bookmark":
            g.polygon([(ix, iy), (ix + 34, iy), (ix + 34, iy + 46),
                       (ix + 17, iy + 32), (ix, iy + 46)],
                      outline=fg, width=6)
        else:
            g.line([(ix + 17, iy + 34), (ix + 17, iy + 2)], fg,
                   width=7)
            g.line([(ix + 3, iy + 16), (ix + 17, iy), (ix + 31, iy + 16)],
                   fg, width=7)
            g.line([(ix, iy + 26), (ix, iy + 46), (ix + 34, iy + 46),
                    (ix + 34, iy + 26)], fg, width=6)
        g.text(x + 104, y + 24, label, "bold", 48, fg)
        x += pw + 28
    g.text(W / 2, H - 92, "@" + account, "xbold", 46, fg,
           anchor="ma")
    return g.finish()


LAYOUTS = {
    "cover_photo": cover_photo,
    "cover_terminal": cover_terminal,
    "compare": compare,
    "calc": calc,
    "steps": steps,
    "check": check,
    "cta": cta,
}
