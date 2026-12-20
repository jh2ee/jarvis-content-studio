#!/usr/bin/env python3
"""P1 컷 후보 추출 — 원본은 건드리지 않고 후보 IN/OUT만 낸다.

dot 합의(TOOL-ADOPTION.md): 자동 확정 금지, 후보만 Player/에디터에서 승인.
- 무음 구간(ffmpeg silencedetect): 0.3초 초과 무음 = 컷 후보 (편집 규칙 3)
  단, 결과 화면처럼 의미 있는 정지는 사람이 승인해야 하므로 후보로만 표시.
- 장면 경계(ffmpeg scene select): 화면이 크게 바뀐 지점 = 컷 경계 후보.
사용: python3 cut_candidates.py <video.mp4> [--silence-db -35] [--min-silence 0.3]
      [--scene-threshold 0.4]
출력: JSON {duration, silence_cuts:[{start,end,dur,keep_head}], scene_cuts:[t...],
            suggested_segments:[{in,out,dur}]}
keep_head: 단어 0.1초 앞 컷 규칙 — 무음 시작+0.1초까지는 남기는 것을 제안.
"""
import argparse, json, re, subprocess, sys


def probe_duration(path):
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                        "format=duration", "-of", "csv=p=0", path],
                       capture_output=True, text=True)
    return float(r.stdout.strip() or 0)


def silences(path, db, min_dur):
    r = subprocess.run(["ffmpeg", "-i", path, "-af",
                        f"silencedetect=noise={db}dB:d={min_dur}",
                        "-f", "null", "-"], capture_output=True, text=True)
    starts = [float(x) for x in re.findall(r"silence_start: ([\d.]+)", r.stderr)]
    ends = [(float(x), float(d)) for x, d in
            re.findall(r"silence_end: ([\d.]+) \| silence_duration: ([\d.]+)",
                       r.stderr)]
    out = []
    for i, s in enumerate(starts):
        e, d = ends[i] if i < len(ends) else (None, None)
        out.append({"start": round(s, 3),
                    "end": round(e, 3) if e else None,
                    "dur": round(d, 3) if d else None,
                    "keep_head_until": round(s + 0.1, 3)})
    return out


def scene_cuts(path, threshold):
    r = subprocess.run(
        ["ffmpeg", "-i", path, "-filter:v",
         f"select='gt(scene,{threshold})',showinfo", "-f", "null", "-"],
        capture_output=True, text=True)
    raw = sorted({round(float(x), 3)
                  for x in re.findall(r"pts_time:([\d.]+)", r.stderr)})
    out = []
    for t in raw:  # 0.5초 이내 중복 경계 병합 (디졸브 구간 다중 검출 방지)
        if not out or t - out[-1] >= 0.5:
            out.append(t)
    return out


def suggested_segments(duration, silence_cuts):
    """무음 후보를 전부 승인했다고 가정한 유지 구간(미리보기용, 확정 아님)."""
    segs, cur = [], 0.0
    for s in silence_cuts:
        if s["end"] is None:
            continue
        cut_from = s["keep_head_until"]
        if cut_from > cur:
            segs.append({"in": round(cur, 3), "out": round(cut_from, 3),
                         "dur": round(cut_from - cur, 3)})
        cur = max(cur, s["end"] - 0.05)  # 다음 단어 0.05초 전부터 유지
    if duration > cur:
        segs.append({"in": round(cur, 3), "out": round(duration, 3),
                     "dur": round(duration - cur, 3)})
    return [s for s in segs if s["dur"] >= 0.2]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("video")
    ap.add_argument("--silence-db", type=float, default=-35)
    ap.add_argument("--min-silence", type=float, default=0.3)
    ap.add_argument("--scene-threshold", type=float, default=0.15,
                    help="실측: 하드컷 영상 0.15에서 경계 8/8 검출, 디졸브는 0.08에서도 일부만 — 후보 승인 전제")
    a = ap.parse_args()
    dur = probe_duration(a.video)
    sc = silences(a.video, a.silence_db, a.min_silence)
    print(json.dumps({
        "video": a.video, "duration": round(dur, 3),
        "note": "후보일 뿐 자동 확정 아님 — 에디터에서 승인 후 적용",
        "silence_cuts": sc,
        "scene_cuts": scene_cuts(a.video, a.scene_threshold),
        "suggested_segments": suggested_segments(dur, sc),
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
