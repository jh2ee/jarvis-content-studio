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
prefix="$root/.conda"
command -v conda >/dev/null || { echo "Missing conda; see ENVIRONMENT.md" >&2; exit 1; }
# npm is checked only after Node selection below: checking it first can
# pass with an npm paired to the wrong Node (dot review, PR #11).
# A login shell can resolve a different Node than an interactive one
# (first macos-15 CI failure). Select the pinned Node (.nvmrc) instead
# of assuming PATH is already right, and say exactly what was picked.
node_ok() { command -v node >/dev/null && node -e 'process.exit(process.versions.node.startsWith("24.") ? 0 : 1)'; }
if ! node_ok; then
  if [ -s "${NVM_DIR:-$HOME/.nvm}/nvm.sh" ]; then
    # shellcheck disable=SC1091
    . "${NVM_DIR:-$HOME/.nvm}/nvm.sh"
    nvm use >/dev/null 2>&1 || nvm install >/dev/null 2>&1 || true
  fi
fi
if ! node_ok && command -v fnm >/dev/null; then
  eval "$(fnm env --shell bash)"
  fnm use >/dev/null 2>&1 || fnm install >/dev/null 2>&1 || true
fi
if ! node_ok; then
  echo "Node 24 is required (.nvmrc). Found: $(command -v node || echo none) $(node -v 2>/dev/null || echo 'no version')." >&2
  echo "Install/select it (nvm install && nvm use, or fnm install && fnm use), then rerun. Diagnose: python3 studio/doctor.py" >&2
  exit 1
fi
node_bin="$(dirname "$(command -v node)")"
# npm must come from the same bin as the selected Node; if PATH resolves
# a different npm, put the selected bin first and re-check.
if [ "$(dirname "$(command -v npm 2>/dev/null || echo /none/npm)")" != "$node_bin" ]; then
  PATH="$node_bin:$PATH"
  hash -r
fi
command -v npm >/dev/null || { echo "Missing npm next to Node ($node_bin); see ENVIRONMENT.md" >&2; exit 1; }
if [ "$(dirname "$(command -v npm)")" != "$node_bin" ]; then
  echo "npm ($(command -v npm)) is not paired with Node ($node_bin/node)." >&2
  exit 1
fi
echo "Using Node $(node -v) at $(command -v node) with npm $(npm -v) at $(command -v npm)"
# The selection above dies with this script. Persist it so a fresh shell
# starting the server resolves the same Node 24: source .node-env.sh
printf 'export PATH="%s:$PATH"\n' "$node_bin" > "$root/.node-env.sh"
echo "Wrote $root/.node-env.sh (source it before starting the server in a new shell)"
if [ -f "$prefix/conda-meta/history" ]; then
  conda env update --prefix "$prefix" --file environment.yml
else
  conda env create --prefix "$prefix" --file environment.yml
fi
python_cmd=(conda run --no-capture-output --prefix "$prefix" python)
if [ "$align" -eq 1 ]; then
  "${python_cmd[@]}" -m pip install --only-binary=:all: -r requirements-align.txt
fi
"${python_cmd[@]}" -m pip check
"${python_cmd[@]}" -c 'from io import BytesIO; import numpy; from PIL import Image; Image.new("RGB", (1, 1)).save(BytesIO(), format="PNG"); print(f"Python dependency check: NumPy {numpy.__version__}, Pillow {Image.__version__}")'
cd "$root/reels-pipeline"
npm ci --no-audit --no-fund
"${python_cmd[@]}" scripts/make_sfx.py
"${python_cmd[@]}" scripts/validate.py examples/demo.json
if [ "$render" -eq 1 ]; then
  mkdir -p out
  conda run --no-capture-output --prefix "$prefix" ./node_modules/.bin/remotion browser ensure
  conda run --no-capture-output --prefix "$prefix" ./node_modules/.bin/remotion render src/index.ts demo out/demo.mp4
fi
printf '%s\n' 'Start the editor from the repository root (same Node 24 in a fresh shell):' \
  '  source .node-env.sh && conda run --no-capture-output --prefix ./.conda python studio/server.py' \
  'Open http://localhost:8770/editor'
