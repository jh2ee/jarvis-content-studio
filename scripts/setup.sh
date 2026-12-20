#!/usr/bin/env bash
set -euo pipefail
usage() {
  printf '%s\n' 'Usage: bash scripts/setup.sh [--align] [--render]' \
    '--align: also install optional faster-whisper dependencies' \
    '--render: also install the Remotion browser and render the public demo'
}
align=0
render=0
while [ "$#" -gt 0 ]; do
  case "$1" in
    --align) align=1 ;;
    --render) render=1 ;;
    -h|--help) usage; exit 0 ;;
    *) usage >&2; exit 2 ;;
  esac
  shift
done

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$root"
python="${PYTHON:-python3.12}"
for tool in "$python" node npm; do
  command -v "$tool" >/dev/null || { echo "Missing $tool; see ENVIRONMENT.md" >&2; exit 1; }
done
"$python" -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else "Python 3.12 is required; see ENVIRONMENT.md")'
node -e 'if (!process.versions.node.startsWith("24.")) { console.error("Node 24 is required; run nvm use"); process.exit(1); }'
if [ -x .venv-fw/bin/python ]; then
  .venv-fw/bin/python -c 'import sys; sys.exit(0 if sys.version_info[:2] == (3, 12) else "Existing .venv-fw is not Python 3.12")'
else
  "$python" -m venv .venv-fw
fi
venv_python="$root/.venv-fw/bin/python"
if [ "$align" -eq 1 ]; then
  "$venv_python" -m pip install -r requirements.txt -r requirements-align.txt
else
  "$venv_python" -m pip install -r requirements.txt
fi
"$venv_python" -m pip check
cd "$root/reels-pipeline"
npm ci --no-audit --no-fund
"$venv_python" scripts/make_sfx.py
"$venv_python" scripts/validate.py examples/demo.json
if [ "$render" -eq 1 ]; then
  mkdir -p out
  ./node_modules/.bin/remotion browser ensure
  ./node_modules/.bin/remotion render src/index.ts demo out/demo.mp4
fi
printf '%s\n' 'Start the editor from the repository root: .venv-fw/bin/python studio/server.py' \
  'Open http://localhost:8770/editor'
