"""Diagnose why Studio setup/agent calls fail on this machine.

Prints one JSON object: tool paths and versions, whether Node is the
pinned major, whether the local Codex CLI is present and logged in
(exit code only -- no account details are captured), and whether the
loopback Studio server answers. Exit code is non-zero when a required
check fails, so the output can be pasted into a bug report as-is.
"""
import json
import platform
import re
import shutil
import subprocess
import sys
import urllib.request

REQUIRED_NODE_MAJOR = 24


def parse_major(version):
    match = re.search(r"(\d+)\.", version or "")
    return int(match.group(1)) if match else None


def probe(command, timeout=10):
    path = shutil.which(command[0])
    if not path:
        return {"path": None, "version": None, "ok": False}
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=timeout)
        first = (done.stdout or done.stderr or "").strip().splitlines()
        return {"path": path, "version": first[0][:120] if first else "",
                "ok": done.returncode == 0}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"path": path, "version": None, "ok": False, "error": str(exc)[:200]}


def codex_login():
    if not shutil.which("codex"):
        return {"present": False, "logged_in": None}
    try:
        done = subprocess.run(["codex", "login", "status"],
                              capture_output=True, text=True, timeout=15)
        # Only the exit code is reported; account output stays local.
        return {"present": True, "logged_in": done.returncode == 0}
    except (OSError, subprocess.TimeoutExpired):
        return {"present": True, "logged_in": None}


FFMPEG_HINT = (
    "FFmpeg/ffprobe가 Studio 셸 PATH에 없습니다. `scripts/setup.sh`는 둘 다 "
    "설치하지 않습니다. 별도 단계로 경로를 선택하세요: 기존 Conda 환경에 "
    "설치돼 있으면 그 환경을 활성화하거나 그 환경의 bin을 Studio를 여는 "
    "셸 PATH에 넣고, 없으면 macOS는 `brew install ffmpeg`로 설치하세요. "
    "그 뒤 `command -v ffmpeg ffprobe`와 `ffmpeg -version`, "
    "`ffprobe -version`으로 같은 셸에서 확인하세요.")
CODEX_INSTALL_HINT = (
    "Codex CLI가 없습니다. `scripts/setup.sh`는 설치하지 않으므로 별도 "
    "단계로 설치하세요(예: `npm install -g @openai/codex`). 설치 후 "
    "먼저 `codex login status`로 로그인 상태를 확인하고, 미로그인일 "
    "때만 `codex login`을 실행하세요. "
    "로컬 에이전트 호출을 쓰지 않으면 이 단계는 건너뛰어도 됩니다.")
CODEX_LOGIN_HINT = (
    "Codex CLI는 있지만 로그인돼 있지 않습니다. 먼저 "
    "`codex login status`로 상태를 확인하고, 미로그인이면 "
    "`codex login`을 실행한 뒤 다시 `codex login status`로 "
    "확인하세요.")


def tool_hints(checks):
    """Actionable next steps for the checks that failed (dot PR #11).

    FFmpeg can exist in an existing Conda env yet be absent from the
    Studio shell PATH, and Codex CLI install/login is a separate step
    setup.sh never performs; say so instead of a bare ok=false.
    """
    hints = []
    if not checks["node"].get("major_ok"):
        hints.append(
            "Node 24가 선택되지 않았습니다. 로그인 셸 PATH가 다른 Node를 "
            "잡는 경우가 많습니다. `bash scripts/setup.sh`가 nvm/fnm으로 "
            "자동 선택을 시도하며, 실패하면 node 경로와 버전을 함께 보고하세요.")
    if not (checks["ffmpeg"]["ok"] and checks["ffprobe"]["ok"]):
        hints.append(FFMPEG_HINT)
    if not checks["codex"].get("present"):
        hints.append(CODEX_INSTALL_HINT)
    elif checks["codex"].get("logged_in") is False:
        hints.append(CODEX_LOGIN_HINT)
    return hints


def studio_health(port=8770):
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(f"http://127.0.0.1:{port}/api/health", timeout=3) as resp:
            return {"reachable": resp.status == 200, "status": resp.status}
    except Exception as exc:
        return {"reachable": False, "error": type(exc).__name__}


def diagnose(port=8770):
    node = probe(["node", "-v"])
    node["major_ok"] = parse_major(node["version"]) == REQUIRED_NODE_MAJOR
    checks = {
        "platform": f"{platform.system()} {platform.machine()}",
        "python": sys.version.split()[0],
        "node": node,
        "npm": probe(["npm", "-v"]),
        "conda": probe(["conda", "--version"]),
        "ffmpeg": probe(["ffmpeg", "-version"]),
        "ffprobe": probe(["ffprobe", "-version"]),
        "codex": {**probe(["codex", "--version"]), **codex_login()},
        "studio": studio_health(port),
    }
    checks["required_ok"] = bool(
        node["major_ok"] and checks["npm"]["ok"]
        and checks["conda"]["ok"] and checks["ffmpeg"]["ok"]
        and checks["ffprobe"]["ok"])
    checks["hints"] = tool_hints(checks)
    if checks["hints"]:
        checks["hint"] = checks["hints"][0]
    return checks


def main(argv=None):
    port = int(argv[0]) if argv else 8770
    checks = diagnose(port)
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return 0 if checks["required_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
