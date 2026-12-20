# Reproduce the local studio setup

This repository ships installation settings and a public dummy reel, not a VM
image. Do not copy a real `.env`, tokens, private manuscripts, personal data,
voice recordings, captures or fonts that cannot be redistributed.

## Prerequisites

- Python 3.12 and its venv module; Node 24 (reference patch in `.nvmrc`) and npm.
- On Apple Silicon macOS, use native arm64 tools. With Homebrew, install
  `python@3.12` and `ffmpeg`. With nvm installed, run `nvm install && nvm use`.
- On Linux, install Python 3.12 with venv support and FFmpeg using your
  distribution packages, and use the Node version in `.nvmrc`.
- `ffmpeg` and `ffprobe` must be on PATH for editor audio finishing and cut
  analysis. Remotion's browser download also needs network access and the
  Chromium runtime libraries for your Linux distribution.

From the cloned repository root:

```sh
bash scripts/setup.sh
.venv-fw/bin/python studio/server.py
```

Open http://localhost:8770/editor. The studio binds to loopback only; do not
expose it to the internet. Use `PYTHON=python3 bash scripts/setup.sh` if
`python3` is your Python 3.12 binary.

- `bash scripts/setup.sh --render` also attempts the public demo MP4 render
  at `reels-pipeline/out/demo.mp4`. A manuscript validation pass is not a
  successful MP4 render.
- `bash scripts/setup.sh --align` installs the optional faster-whisper
  dependency in the same `.venv-fw` searched by the studio. The first alignment
  may download model weights. Both flags can be combined.
- The source VM used Ubuntu 24.04.5 LTS (x86_64), Python 3.12.3, Node 24.22.1,
  npm 10.9.4 and FFmpeg/ffprobe 8.1.2 with libx264 and libass.
  Pillow and NumPy were originally installed in different Python environments
  from faster-whisper. This setup consolidates the required packages;
  it does not copy the VM's full environment. Python top-level dependencies
  are pinned; transitive Python dependencies are not locked.

## Public demo vs production assets

The public demo generates SFX/BGM locally. Custom fonts are not shipped in the
public repo; its demo documentation describes system-font fallback. Confirm
appearance and Hangul glyph support on the target computer. The original
voice-generation command depends on a Muse-only TTS executable; use authorized
pre-rendered audio or configure a supported replacement separately. Real work
must be transferred via an approved private route, not a public commit.

## Updating the environment

When a runtime, command or dependency changes, update its pin, lockfile,
this guide and setup script as applicable in the same PR. Record OS/architecture,
versions, fresh-clone setup, editor/API checks and actual render status separately.
