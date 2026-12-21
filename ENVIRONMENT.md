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
- The Remotion browser download needs network access and the Chromium
  runtime libraries on Linux.

`scripts/setup.sh` installs neither FFmpeg nor the Codex CLI. Both are
separate steps below; do them before judging a setup or agent-call failure.

### Step A: select and verify the FFmpeg/ffprobe path

FFmpeg/ffprobe are required for editor audio finishing and cut analysis.
They may already exist inside an existing Conda environment while being
absent from the PATH of the shell that starts Studio — that is a path
selection problem, not a missing install. Pick one:

- Existing Conda environment: activate that environment in the Studio
  shell, or add its `bin` directory to that shell's PATH. Do not modify
  the existing environment to make Studio work.
- No existing install: `brew install ffmpeg` on macOS, or the system
  package on Linux.

Then verify in the same shell that will start Studio:

```sh
command -v ffmpeg ffprobe
ffmpeg -version
ffprobe -version
```

### Step B: install and log in to the Codex CLI (local agent only)

Only needed for local-agent (Codex) calls; skip it for editor/render use.
Install the Codex CLI as its own step (for example
`npm install -g @openai/codex`). After installing, check the existing
login state first — a fresh CLI install often picks up an existing
login, in which case no new login is needed:

```sh
codex login status
# Only if that reports you are not logged in:
codex login
codex login status
```

Run `python3 studio/doctor.py` at any point: it reports the resolved
ffmpeg/ffprobe and codex paths, Codex login state (yes/no only), and the
next step for whichever check failed.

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

The public demo generates SFX/BGM locally. The designated fonts
(Pretendard Black/ExtraBold/Bold, JetBrains Mono Bold) ship in
`reels-pipeline/public/fonts/` with their OFL 1.1 licenses, versions,
sources and SHA-256 sums in `FONTS.md` there. Fonts are included;
clean-clone Mac render verification (font 404 count 0, designated
typefaces loaded) is still pending. The original voice
generation depends on a Muse-only TTS executable. Transfer real work and
authorized audio privately, not in a public commit.

## Updating the environment

When a runtime, command or dependency changes, update its manifest, pins,
lockfile and setup guide as applicable in the same PR. Record OS and versions,
fresh setup, editor access and MP4 status separately.
