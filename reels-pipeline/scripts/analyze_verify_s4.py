#!/usr/bin/env python3
"""Frame + audio evidence for verify-s4 MP4 vs the exported edit state.
- PSNR between Remotion stills (same component/JSON the Player shows) and
  frames extracted from the rendered MP4 at identical frame numbers.
- Audio onset check: RMS envelope of the MP4 mix; voice starts and SFX cue
  times from edit-log timing must coincide with energy rises. BGM is ducked
  under voice, so voice onset = sustained level step, SFX = transient peak
  in the high-passed envelope. Reported as measured, with tolerances."""
import json, os, subprocess, sys
import numpy as np

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
V = os.path.join(ROOT, "out/verify-s4")
log = json.load(open(os.path.join(V, "edit-log.json")))
timing = log["timing"]
result = {"timing": timing, "frames": [], "audio": {}}

def psnr(a, b):
    r = subprocess.run(["ffmpeg", "-v", "info", "-i", a, "-i", b,
                        "-lavfi", "psnr", "-f", "null", "-"],
                       capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "PSNR" in line and "average:" in line:
            return line.split("average:")[1].split()[0]
    return None

for f in [45, 150, 164, 165, 180, 240]:
    still = os.path.join(V, f"frames/still-f{f}.png")
    mp4f = os.path.join(V, f"frames/mp4-f{f}.png")
    if os.path.exists(still) and os.path.exists(mp4f):
        result["frames"].append({"frame": f, "t": round(f / 30, 3),
                                 "psnr_db": psnr(still, mp4f),
                                 "still": os.path.relpath(still, ROOT),
                                 "mp4_frame": os.path.relpath(mp4f, ROOT)})

# decode mix to mono f32 16k
raw = subprocess.run(["ffmpeg", "-v", "error", "-i", os.path.join(V, "verify-s4.mp4"),
                      "-vn", "-ac", "1", "-ar", "16000", "-f", "f32le", "-"],
                     capture_output=True).stdout
x = np.frombuffer(raw, dtype=np.float32)
sr = 16000
hop = 160  # 10ms
n = len(x) // hop
rms = np.sqrt((x[:n * hop].reshape(n, hop) ** 2).mean(axis=1) + 1e-12)
db = 20 * np.log10(rms)
def level(t0, t1):
    a, b = int(t0 * 100), max(int(t0 * 100) + 1, int(t1 * 100))
    return round(float(np.median(db[a:b])), 1)
def peak(t0, t1):
    a, b = int(t0 * 100), max(int(t0 * 100) + 1, int(t1 * 100))
    i = a + int(np.argmax(db[a:b]))
    return {"t": round(i / 100, 2), "db": round(float(db[i]), 1)}

audio = {"duration_s": round(len(x) / sr, 3),
         "expected_total_s": timing["total_dur"], "voice": [], "sfx": []}
for v in timing["voice"]:
    s = v["abs_start"]
    audio["voice"].append({**v,
        "level_before_db": level(max(0, s - 0.35), s - 0.03),
        "level_after_db": level(s + 0.05, s + 0.55),
        "first_peak": peak(s - 0.05, s + 0.6)})
for c in timing["sfx"]:
    t = c["abs_at"]
    audio["sfx"].append({**c, "peak_near": peak(max(0, t - 0.03), t + 0.25),
                         "level_before_db": level(max(0, t - 0.2), t - 0.02)})
result["audio"] = audio
json.dump(result, open(os.path.join(V, "analysis.json"), "w"), ensure_ascii=False, indent=1)
print(json.dumps(result, ensure_ascii=False, indent=1))
