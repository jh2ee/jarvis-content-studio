#!/usr/bin/env python3
"""Real-source capture: run actual local commands and record their output
as JSON for the terminal scene component. This is measured data from this
machine, labeled as such in the reel (never presented as lee's laptop).
Extend: add commands for ollama list, model file sizes, etc. when the
tools exist on the capture machine."""
import subprocess, json, os, datetime

CMDS = [
    ("free -h", ["free", "-h"]),
    ("nproc && uname -srm", None),
    ("python3 --version", ["python3", "--version"]),
    ("ffmpeg -version | head -1", None),
]
out = {"captured_at": datetime.datetime.now().isoformat(timespec="seconds"),
       "machine": "Muse VM (lee 노트북 아님)", "blocks": []}
for label, argv in CMDS:
    if argv:
        r = subprocess.run(argv, capture_output=True, text=True)
        text = (r.stdout + r.stderr).strip()
    else:
        r = subprocess.run(label, shell=True, capture_output=True, text=True)
        text = (r.stdout + r.stderr).strip()
    out["blocks"].append({"cmd": label, "output": text})
    print("$", label); print(text); print()
path = os.path.join(os.path.dirname(__file__), "..", "public", "assets", "terminal-capture.json")
with open(path, "w") as f: json.dump(out, f, ensure_ascii=False, indent=1)
print("saved", path)
