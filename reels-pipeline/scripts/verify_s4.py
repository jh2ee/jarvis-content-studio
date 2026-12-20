#!/usr/bin/env python3
"""S4 verification project: grid cut + next cut, edited through the same
state transitions the Player uses (patch pushes history<=30, undo pops to
future, redo reapplies, new patch clears future). Writes every edit state
plus an edit log with hashes/diffs, and exports the final project JSON.
Voice/caption/word timings are reused verbatim from ram-v7 (C4 Lily)."""
import copy, hashlib, json, os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, "out/verify-s4/states")
os.makedirs(OUT, exist_ok=True)
ram = json.load(open(os.path.join(ROOT, "examples/ram-v7.json")))
s2, s7 = ram["scenes"][2], ram["scenes"][7]

initial = {
    "id": "verify-s4", "excerpt": True, "account": ram["account"], "theme": ram["theme"],
    "bpm": ram["bpm"], "bgm": ram["bgm"], "voice": ram["voice"],
    "scenes": [
        {"type": "grid", "dur": s2["dur"], "transition": "whip",
         "caption": s2["caption"], "emphasis": s2["emphasis"],
         "voice_text": s2["voice_text"], "voice": s2["voice"], "words": s2["words"],
         "sfx": s2["sfx"], "source": "파일 크기 기준 · 실행 보장 아님",
         "grid": {"title": "내 RAM, 첫 후보는?", "cols": 2, "note": "파일 크기 ≠ 필요한 RAM",
                  "cells": [
                      {"label": "8GB", "sub": "Qwen3 4B · 약 2.5GB", "highlight": True},
                      {"label": "16GB", "sub": "Qwen3 8B · 약 5.2GB"},
                      {"label": "32GB", "sub": "Qwen3 14B · 약 9.3GB"},
                      {"label": "32B 주의", "sub": "파일만 약 20GB"}]}},
        {"type": "hook", "dur": s7["dur"], "transition": "flash",
         "caption": s7["caption"], "emphasis": s7["emphasis"], "hook": s7["hook"],
         "voice_text": s7["voice_text"], "voice": s7["voice"], "words": s7["words"],
         "sfx": [{"at": 0, "name": "whoosh"}] + s7["sfx"], "source": s7["source"]},
    ],
}


class Editor:
    """Mirrors src/preview-app.tsx patch/undo/redo semantics exactly."""
    def __init__(self, proj):
        self.proj, self.history, self.future = proj, [], []
    def patch(self, scene_idx, patch):
        self.history = (self.history + [self.proj])[-30:]
        self.future = []
        scenes = [({**s, **patch} if i == scene_idx else s)
                  for i, s in enumerate(self.proj["scenes"])]
        self.proj = {**self.proj, "scenes": scenes}
    def undo(self):
        if not self.history: return False
        self.future = [self.proj] + self.future
        self.proj = self.history.pop()
        return True
    def redo(self):
        if not self.future: return False
        self.history = (self.history + [self.proj])[-30:]
        self.proj = self.future.pop(0)
        return True


def h(p): return hashlib.sha256(json.dumps(p, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
def save(name, proj):
    json.dump(proj, open(os.path.join(OUT, name), "w"), ensure_ascii=False, indent=1)
    return h(proj)

ed = Editor(copy.deepcopy(initial))
log = []
def record(step, op, expect):
    total = round(sum(s["dur"] for s in ed.proj["scenes"]), 3)
    log.append({"step": step, "op": op, "hash": save(f"{step}.json", ed.proj),
                "total_dur": total, "scene0_dur": ed.proj["scenes"][0]["dur"],
                "cell0_src": ed.proj["scenes"][0]["grid"]["cells"][0].get("src"),
                "history": len(ed.history), "future": len(ed.future), "expect": expect})
    print(step, op, log[-1])

record("00-initial", "load grid cut + next cut (voice from ram-v7)", "cell0 label-only, dur 5.202")
# 1) cell image replacement (Player inspector select -> patch grid)
g = copy.deepcopy(ed.proj["scenes"][0]["grid"])
g["cells"][0] = {**g["cells"][0], "src": "assets/ram-taskmanager-capture.png", "kind": "capture"}
ed.patch(0, {"grid": g})
record("01-cell-replaced", "grid cell0 image: none -> assets/ram-taskmanager-capture.png (capture)",
       "cell0_src set, dur unchanged")
# 2) cut length change (timeline drag rounds to 0.5s steps in Player)
ed.patch(0, {"dur": 5.5})
record("02-duration-changed", "scene0 dur 5.202 -> 5.5 (drag, 0.5s snap)", "total 9.975s")
# 3) undo -> duration reverts, cell replacement stays
assert ed.undo()
record("03-undo", "undo", "dur back to 5.202, cell0_src still set")
assert ed.proj["scenes"][0]["dur"] == s2["dur"]
assert ed.proj["scenes"][0]["grid"]["cells"][0].get("src")
# 4) redo -> duration reapplied, identical to step 02
assert ed.redo()
record("04-redo", "redo (재적용)", "hash == 02 hash")
assert log[-1]["hash"] == log[2]["hash"], "redo state != pre-undo state"
# export final
json.dump(ed.proj, open(os.path.join(ROOT, "examples/verify-s4.json"), "w"),
          ensure_ascii=False, indent=1)
starts, acc = [], 0.0
for s in ed.proj["scenes"]:
    starts.append(round(acc, 3)); acc += s["dur"]
timing = {"fps": 30, "total_dur": round(acc, 3), "scene_starts": starts,
          "cut_boundary_frame": round(starts[1] * 30),
          "voice": [{"scene": i, "abs_start": round(starts[i] + s["voice"]["at"], 3),
                     "abs_end": round(starts[i] + s["voice"]["at"] + s["voice"]["dur"], 3),
                     "src": s["voice"]["src"]} for i, s in enumerate(ed.proj["scenes"])],
          "sfx": [{"scene": i, "abs_at": round(starts[i] + c["at"], 3), "name": c["name"]}
                  for i, s in enumerate(ed.proj["scenes"]) for c in s["sfx"]],
          "words": [{"scene": i, "w": w["w"], "abs_start": round(starts[i] + w["start"], 3),
                     "abs_end": round(starts[i] + w["end"], 3)}
                    for i, s in enumerate(ed.proj["scenes"]) for w in s["words"]]}
json.dump({"steps": log, "timing": timing},
          open(os.path.join(ROOT, "out/verify-s4/edit-log.json"), "w"),
          ensure_ascii=False, indent=1)
print("exported examples/verify-s4.json total", timing["total_dur"], "s")
