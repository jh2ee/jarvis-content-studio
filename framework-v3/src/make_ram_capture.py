#!/usr/bin/env python3
"""make_ram_capture — ram-taskmanager-capture 슬롯용 실제 캡처 생성.

이 머신에서 실제 명령(free -h)을 실행해 그 출력을 터미널 형태로
렌더링한다. 스크린샷이 아니므로 이미지 안에 '실제 명령 출력 렌더링 ·
수치 가공 없음'을 명시한다. 가짜 수치 금지: 큰 숫자 콜아웃도 free -h
출력 토큰 그대로이며, 사용률 바만 /proc/meminfo 값으로 계산해
계산식을 표기한다. 사용자명/호스트명은 넣지 않는다 (masking).

v1 폐기 사유: free -h 표 오른쪽(buff/cache·available)이 잘린 slop.
v2는 표 전체가 들어가게 폰트를 자동 축소하고, 핵심 수치를 크게 병기.

출력: assets/captures/ram-taskmanager-capture.png (1600x760)
이후 src/capture_slots.py sync + produce_cards 재실행으로 카드에 반영.
"""
import os, subprocess
from datetime import datetime, timezone, timedelta
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "assets", "captures",
                   "ram-taskmanager-capture.png")
KST = timezone(timedelta(hours=9))
W, H = 1600, 760
BG, BAR_BG, FG, DIM, ACCENT, WARN = (
    (13, 17, 23), (33, 38, 45), (230, 237, 243), (139, 148, 158),
    (63, 185, 80), (248, 81, 73))


def font(name, size):
    return ImageFont.truetype(os.path.join(ROOT, "fonts", name), size)


def run(cmd):
    return subprocess.run(cmd, shell=True, capture_output=True,
                          text=True, check=True).stdout.rstrip("\n")


def main():
    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")
    free_h = run("free -h")
    mem = [ln for ln in free_h.splitlines() if ln.startswith("Mem:")][0]
    # Mem: total used free shared buff/cache available — 토큰 그대로 사용
    _, total, used, _free, _shared, _buff, available = mem.split()
    kv = {}
    for line in run("grep -E '^(MemTotal|MemAvailable):' "
                    "/proc/meminfo").splitlines():
        k, v = line.split(":")
        kv[k] = int(v.split()[0])
    used_pct = 100 * (1 - kv["MemAvailable"] / kv["MemTotal"])

    img = Image.new("RGB", (W, H), BG)
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, W, 64], fill=BAR_BG)
    for i, c in enumerate([(248, 81, 73), (210, 153, 34), (63, 185, 80)]):
        d.ellipse([28 + i * 44, 20, 52 + i * 44, 44], fill=c)
    d.text((W / 2, 32), "terminal — memory (실제 명령 출력 렌더링)",
           font=font("Pretendard-Bold.otf", 30), fill=FG, anchor="mm")

    x = 56
    # 핵심 수치 콜아웃 (free -h 값 그대로, 카드 축소 시에도 읽히게)
    cols = [("총 RAM (total)", total, FG),
            ("사용 중 (used)", used, WARN),
            ("남은 여유 (available)", available, WARN)]
    col_w = (W - x * 2) / 3
    for i, (label, value, color) in enumerate(cols):
        cx = x + i * col_w
        d.text((cx, 96), label, font=font("Pretendard-Bold.otf", 34),
               fill=DIM)
        d.text((cx, 142), value, font=font("Pretendard-Black.otf", 108),
               fill=color)
    # 사용률 바
    y = 292
    d.text((x, y), f"사용 중 비율 (1 - MemAvailable/MemTotal) = "
                   f"{used_pct:.1f}%",
           font=font("Pretendard-Bold.otf", 36), fill=FG)
    y += 56
    bw = W - x * 2
    d.rounded_rectangle([x, y, x + bw, y + 42], 12, fill=BAR_BG)
    d.rounded_rectangle([x, y, x + bw * used_pct / 100, y + 42], 12,
                        fill=WARN if used_pct > 85 else ACCENT)
    y += 42 + 34
    # 터미널 원문 (표 전체가 들어가도록 폰트 자동 축소, 잘림 금지)
    lines = ["$ free -h"] + free_h.splitlines()
    size = 40
    while size > 20:
        f = font("JetBrainsMono-Regular.ttf", size)
        if max(d.textlength(ln, font=f) for ln in lines) <= W - x * 2:
            break
        size -= 1
    mono = font("JetBrainsMono-Regular.ttf", size)
    mono_b = font("JetBrainsMono-Bold.ttf", size)
    for ln in lines:
        color = ACCENT if ln.startswith("$") else \
            (WARN if ln.startswith("Mem:") else FG)
        d.text((x, y), ln, font=mono_b if ln.startswith(("$", "Mem:"))
               else mono, fill=color)
        y += size + 16
    y += 10
    d.text((x, y),
           f"실제 명령 출력 렌더링 · 스크린샷 아님 · 수치 가공 없음 · {now} · "
           "작업 머신(VM) 기준, 사용자명 가림",
           font=font("Pretendard-Medium.otf", 30), fill=DIM)
    assert y + 44 <= H, f"캡처 내용 넘침 y={y}"
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    img.save(OUT)
    print(f"saved {OUT} ({W}x{H}) mono={size}px total={total} "
          f"used={used} available={available} pct={used_pct:.1f}% {now}")
    print(free_h)


if __name__ == "__main__":
    main()
