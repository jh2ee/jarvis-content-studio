# Reproduce the local studio setup

The public repo includes the installer and dummy reel, not a VM image, private
assets, or credentials. The installer creates a project-local Conda environment
in `.conda/`, not a Python venv, and does not modify Conda base.

## Prerequisites

- Conda on PATH, such as [Miniforge](https://github.com/conda-forge/miniforge).
  Use a native arm64 installer on Apple Silicon and the correct architecture on
  Linux. The environment manifest installs Python 3.12, NumPy and Pillow
  from conda-forge as binaries. Do not run pip for the base setup.
- Node 24 and npm; if you use nvm, run `nvm install && nvm use` in the repo.
- Install FFmpeg/ffprobe for editor audio finishing and cut analysis (e.g.
  `brew install ffmpeg` on macOS, or the system package on Linux).
  The Remotion browser download needs network access and the Chromium
  runtime libraries on Linux.

From the repository root:

```sh
bash scripts/setup.sh && \
  conda run --no-capture-output --prefix ./.conda python studio/server.py
```

Start the server only once setup succeeds. If it is already running during
setup, stop it with Ctrl+C, then restart it from the same Conda prefix.
Open http://localhost:8770/editor. The server binds to loopback only; do not
expose it to the internet. If you cloned the older venv revision of this branch,
pull the update and use the Conda commands above. Setup does not touch your old
venv.

- `bash scripts/setup.sh --render` also attempts to create
  `reels-pipeline/out/demo.mp4`. Manuscript validation alone is not an MP4 test.
- `bash scripts/setup.sh --align` adds optional faster-whisper to the same
  environment as the server. The first transcription may download model
  weights. Flags can be combined.
- The source VM used Ubuntu 24.04.5 LTS (x86_64), Python 3.12.3, Node 24.22.1,
  npm 10.9.4 and FFmpeg/ffprobe 8.1.2. Its Python packages were spread across
  multiple environments. This installer consolidates them; it does not copy
  that VM or lock Python's transitive packages.

## Public demo vs production assets

The public demo generates SFX/BGM locally. Custom fonts are not shipped; verify
the system-font fallback and Hangul on the machine you use. The original voice
generation depends on a Muse-only TTS executable. Transfer real work and
authorized audio privately, not in a public commit.

## Updating the environment

When a runtime, command or dependency changes, update its manifest, pins,
lockfile and setup guide as applicable in the same PR. Record OS and versions,
fresh setup, editor access and MP4 status separately.
