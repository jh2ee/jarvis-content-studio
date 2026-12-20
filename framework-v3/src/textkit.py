"""textkit — raster drawing primitives for framework-v3.

Everything is drawn directly with Pillow at SSx supersampling and
downscaled once at the end. Coordinates in layout code are final-canvas
pixels (1080x1350); this module multiplies by SS internally.
"""
import os, re
from PIL import Image, ImageDraw, ImageFont, ImageFilter

W, H, SS = 1080, 1350, 2
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FONT_DIR = os.path.join(ROOT, "fonts")

_WEIGHTS = {
    "black": "Pretendard-Black.otf",
    "xbold": "Pretendard-ExtraBold.otf",
    "bold": "Pretendard-Bold.otf",
    "semi": "Pretendard-SemiBold.otf",
    "medium": "Pretendard-Medium.otf",
    "regular": "Pretendard-Regular.otf",
    "mono": "JetBrainsMono-Regular.ttf",
    "mono-bold": "JetBrainsMono-Bold.ttf",
}
_cache = {}


def font(weight, size):
    """size = final-canvas px; loaded at SSx."""
    key = (weight, int(size))
    if key not in _cache:
        _cache[key] = ImageFont.truetype(
            os.path.join(FONT_DIR, _WEIGHTS[weight]), int(size) * SS)
    return _cache[key]


def text_w(s, weight, size):
    f = font(weight, size)
    return f.getlength(s) / SS


def parse_markup(line):
    """'*keyword*' -> key run, '~struck~' -> strike run, rest plain."""
    parts = re.split(r"(\*[^*]+\*|~[^~]+~)", line)
    segs = []
    for p in parts:
        if not p:
            continue
        if p.startswith("*") and p.endswith("*"):
            segs.append((p[1:-1], "key"))
        elif p.startswith("~") and p.endswith("~"):
            segs.append((p[1:-1], "strike"))
        else:
            segs.append((p, "plain"))
    return segs


def runs_w(segs, weight, size):
    pad = size * 0.14
    total = 0
    for text, kind in segs:
        total += text_w(text, weight, size)
        if kind == "key":
            total += pad * 2 + size * 0.07
    return total


def fit_size(segs, weight, max_w, start, floor=40):
    size = start
    while size > floor and runs_w(segs, weight, size) > max_w:
        size -= 2
    return size


def fit_lines(lines, weight, max_w, start, floor=40):
    """One size for all lines so the block stays visually uniform."""
    return min(fit_size(parse_markup(l), weight, max_w, start, floor)
               for l in lines)


def wrap(s, weight, size, max_w):
    """Word wrap; falls back to char breaks for long Korean runs."""
    lines, cur = [], ""
    for word in s.split(" "):
        trial = (cur + " " + word).strip()
        if text_w(trial, weight, size) <= max_w or not cur:
            if text_w(trial, weight, size) > max_w and not cur:
                buf = ""
                for ch in word:
                    if text_w(buf + ch, weight, size) > max_w and buf:
                        lines.append(buf)
                        buf = ch
                    else:
                        buf += ch
                cur = buf
            else:
                cur = trial
        else:
            lines.append(cur)
            cur = word
    if cur:
        lines.append(cur)
    return lines


def load_cover(path, w, h, focus=(0.5, 0.5), zoom=1.0):
    """Open image, crop-to-fill w x h (final px), focus = (fx, fy) 0..1.
    zoom > 1 crops tighter (e.g. to push an asset flaw out of frame)."""
    img = Image.open(path).convert("RGB")
    tw, th = int(w * SS), int(h * SS)
    scale = max(tw / img.width, th / img.height) * zoom
    img = img.resize((round(img.width * scale), round(img.height * scale)),
                     Image.LANCZOS)
    x = int((img.width - tw) * focus[0])
    y = int((img.height - th) * focus[1])
    return img.crop((x, y, x + tw, y + th))


class G:
    """Scaled drawing surface. All inputs in final-canvas px."""

    def __init__(self, bg):
        self.img = Image.new("RGB", (W * SS, H * SS), bg)
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def _b(self, x, y, w, h):
        return [x * SS, y * SS, (x + w) * SS, (y + h) * SS]

    def rect(self, x, y, w, h, fill):
        self.d.rectangle(self._b(x, y, w, h), fill=fill)

    def rrect(self, x, y, w, h, r, fill=None, outline=None, width=1):
        self.d.rounded_rectangle(self._b(x, y, w, h), radius=r * SS,
                                 fill=fill, outline=outline,
                                 width=max(1, int(width * SS)))

    def line(self, pts, fill, width=2):
        self.d.line([(x * SS, y * SS) for x, y in pts], fill=fill,
                    width=max(1, int(width * SS)), joint="curve")

    def ellipse(self, x, y, w, h, fill=None, outline=None, width=1):
        self.d.ellipse(self._b(x, y, w, h), fill=fill, outline=outline,
                       width=max(1, int(width * SS)))

    def polygon(self, pts, fill=None, outline=None, width=1):
        self.d.polygon([(x * SS, y * SS) for x, y in pts], fill=fill,
                       outline=outline, width=max(1, int(width * SS)))

    def text(self, x, y, s, weight, size, fill, anchor="la",
             stroke=0, stroke_fill=None):
        self.d.text((x * SS, y * SS), s, font=font(weight, size), fill=fill,
                    anchor=anchor, stroke_width=int(stroke * SS),
                    stroke_fill=stroke_fill)

    def paste(self, img, x, y):
        self.img.paste(img, (int(x * SS), int(y * SS)))
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def scrim(self, y0, y1, max_alpha=238, color=(0, 0, 0), flip=False):
        """Vertical gradient overlay between y0..y1 (final px)."""
        h = int((y1 - y0) * SS)
        grad = Image.new("L", (1, h))
        for i in range(h):
            t = i / max(1, h - 1)
            grad.putpixel((0, i), int(max_alpha * (t ** 1.35)))
        if flip:
            grad = grad.transpose(Image.FLIP_TOP_BOTTOM)
        overlay = Image.new("RGBA", (W * SS, h), color + (0,))
        overlay.putalpha(grad.resize((W * SS, h)))
        self.img.paste(overlay, (0, int(y0 * SS)), overlay)
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def pattern_text(self, s, weight, size, rgba, angle=-6, gap_x=1.15,
                     gap_y=1.25):
        """Dense repeating-text field filling the whole canvas."""
        ov = Image.new("RGBA", (W * SS * 2, H * SS * 2), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        f = font(weight, size)
        tw = f.getlength(s) * gap_x
        th = size * SS * gap_y
        row = 0
        y = -th
        while y < ov.height + th:
            x = -tw + (tw / 2 if row % 2 else 0)
            while x < ov.width + tw:
                od.text((x, y), s, font=f, fill=rgba, anchor="la")
                x += tw
            y += th
            row += 1
        ov = ov.rotate(angle, resample=Image.BICUBIC, center=(ov.width / 2, ov.height / 2))
        crop = ov.crop((W * SS // 2, H * SS // 2,
                        W * SS // 2 + W * SS, H * SS // 2 + H * SS))
        self.img.paste(crop, (0, 0), crop)
        self.d = ImageDraw.Draw(self.img, "RGBA")

    def runs(self, x, y, segs, weight, size, styles, align="left"):
        """Draw markup runs. styles: kind -> (fill, bg|None).
        y = top of line box. Returns total width drawn."""
        total = runs_w(segs, weight, size)
        if align == "center":
            x -= total / 2
        elif align == "right":
            x -= total
        pad = size * 0.14
        cx = x
        for text, kind in segs:
            fill, bg = styles.get(kind, styles["plain"])
            tw = text_w(text, weight, size)
            if kind == "key":
                # pad space is reserved even when bg is None (shadow pass)
                if bg is not None:
                    self.rrect(cx, y - size * 0.02, tw + pad * 2, size * 1.20,
                               size * 0.14, fill=bg)
                self.text(cx + pad, y + size * 0.10, text, weight, size, fill)
                cx += tw + pad * 2 + size * 0.07
            else:
                self.text(cx, y + size * 0.10, text, weight, size, fill)
                if kind == "strike":
                    sy = y + size * 0.62
                    self.line([(cx - 4, sy + size * 0.05),
                               (cx + tw + 4, sy - size * 0.05)],
                              fill=styles.get("strike_line", (255, 64, 48)),
                              width=max(5, size * 0.09))
                cx += tw
        return total

    def finish(self):
        return self.img.resize((W, H), Image.LANCZOS)
