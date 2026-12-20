#!/usr/bin/env python3
"""렌더 마무리 오디오 정규화 — 2패스 loudnorm으로 -14 LUFS / TP -1dB.

실측(2026-12-20): ram-v7.mp4는 -19.13 LUFS로 목표(-14)보다 5dB 조용했다.
렌더 파이프라인에 정규화가 빠져 있던 결함이라 마무리 단계로 분리한다.
사용: python3 finish_audio.py in.mp4 [out.mp4] [--target -14] [--tp -1]
원본은 덮어쓰지 않는다. 끝나면 결과 라우드니스를 다시 측정해 출력한다.
"""
import argparse, json, re, subprocess, sys


def measure(path):
    r = subprocess.run(["ffmpeg", "-i", path, "-af",
                        "loudnorm=print_format=json", "-f", "null", "-"],
                       capture_output=True, text=True)
    m = re.search(r"\{\s*\"input_i\".*?\}", r.stderr, re.S)
    return json.loads(m.group(0)) if m else {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src")
    ap.add_argument("dst", nargs="?")
    ap.add_argument("--target", type=float, default=-14.0)
    ap.add_argument("--tp", type=float, default=-1.5,
                    help="엄격 상한 -1.0 dBTP에 여유를 둔 기본값 (dot 지적: -0.92는 PASS 아님)")
    a = ap.parse_args()
    dst = a.dst or a.src.rsplit(".", 1)[0] + "-norm.mp4"
    before = measure(a.src)
    print(f"전: {before.get('input_i')} LUFS, TP {before.get('input_tp')} dB")
    filt = (f"loudnorm=I={a.target}:TP={a.tp}:LRA=11:"
            f"measured_I={before['input_i']}:measured_TP={before['input_tp']}:"
            f"measured_LRA={before['input_lra']}:"
            f"measured_thresh={before['input_thresh']}:"
            f"offset={before['target_offset']}:linear=true")
    r = subprocess.run(["ffmpeg", "-y", "-i", a.src, "-c:v", "copy",
                        "-af", filt, "-c:a", "aac", "-b:a", "192k", dst],
                       capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr[-800:]); return 1
    after = measure(dst)
    print(f"후: {after.get('input_i')} LUFS, TP {after.get('input_tp')} dB -> {dst}")
    ok = abs(float(after["input_i"]) - a.target) <= 0.5 and \
        float(after["input_tp"]) <= -1.0
    print("PASS" if ok else "FAIL: 목표 범위 밖")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
