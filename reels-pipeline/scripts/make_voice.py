#!/usr/bin/env python3
"""Voice + word-timing generation for reels-pipeline.

Input manuscript JSON must carry:
  voice: {id, name, language, speed}
  scenes[].caption      on-screen caption text
  scenes[].voice_text   spoken form (numbers/abbreviations spelled out);
                        falls back to caption when absent

For each scene this synthesizes one TTS clip (scene = one breath unit,
so cuts land on sentence boundaries), measures its real duration with
ffprobe, sets scene.dur = voice duration + pads, and allocates word
timings across the measured voice span weighted by spoken length
(Hangul syllables + digit/letter expansion). Caption words therefore
pop in sync with the voice instead of an even split.

Usage:
  python3 scripts/make_voice.py examples/ram-v7.src.json examples/ram-v7.json
Audio lands in public/voice/<reel-id>/scene-<i>.mp3 (Remotion staticFile).
"""
import json
import pathlib
import re
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
LEAD = 0.12   # voice starts this far into the scene (cut impact first)
TAIL = 0.45   # breathing room after the sentence before the next cut


def probe_duration(path: pathlib.Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "csv=p=0", str(path)],
        capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def word_weight(word: str) -> float:
    """Rough spoken length: Hangul syllable = 1, digit run = 2.2/digit
    (148.5 -> 백사십팔 점 오), latin letter = 0.9 (GB -> 기가바이트 is
    longer, but voice_text already spells those out; caption words keep
    the short form, so weight latin generously)."""
    w = 0.0
    for ch in word:
        if "가" <= ch <= "힣":
            w += 1.0
        elif ch.isdigit():
            w += 2.2
        elif ch.isalpha():
            w += 1.6
        elif ch in ".,!?":
            w += 1.2  # pause
    return max(w, 0.6)


def word_timings(caption: str, start: float, span: float):
    words = caption.split()
    weights = [word_weight(w) for w in words]
    total = sum(weights)
    out, t = [], start
    for w, wt in zip(words, weights):
        d = span * wt / total
        out.append({"w": w, "start": round(t, 3), "end": round(t + d, 3)})
        t += d
    return out


def main() -> int:
    src = pathlib.Path(sys.argv[1])
    dst = pathlib.Path(sys.argv[2])
    data = json.loads(src.read_text())
    voice = data["voice"]
    out_dir = ROOT / "public" / "voice" / data["id"]
    out_dir.mkdir(parents=True, exist_ok=True)

    for i, scene in enumerate(data["scenes"]):
        text = scene.get("voice_text") or scene["caption"]
        mp3 = out_dir / f"scene-{i}.mp3"
        r = subprocess.run(
            ["/opt/hatch/bin/tts", "speak", "--voice", voice["id"],
             "--language", voice.get("language", "ko"),
             "--speed", str(voice.get("speed", 100)),
             "--output", str(mp3), "--text-stdin"],
            input=text, capture_output=True, text=True)
        if r.returncode != 0:
            print(f"scene {i} TTS failed: {r.stdout} {r.stderr}", file=sys.stderr)
            return 1
        info = json.loads(r.stdout.strip().splitlines()[-1])
        if info.get("voice") != voice["id"]:
            print(f"scene {i} voice substituted: {info.get('voice')}", file=sys.stderr)
            return 1
        dur = probe_duration(mp3)
        scene["voice"] = {"src": f"voice/{data['id']}/scene-{i}.mp3",
                          "at": LEAD, "dur": round(dur, 3)}
        scene["dur"] = round(LEAD + dur + TAIL, 3)
        scene["words"] = word_timings(scene["caption"], LEAD, dur)
        print(f"scene {i}: voice {dur:.2f}s -> scene {scene['dur']:.2f}s  {text[:40]}")

    dst.write_text(json.dumps(data, ensure_ascii=False, indent=2))
    total = sum(s["dur"] for s in data["scenes"])
    print(f"wrote {dst}  total {total:.1f}s  voice={voice['id']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
