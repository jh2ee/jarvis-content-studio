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
        "codex": {**probe(["codex", "--version"]), **codex_login()},
        "studio": studio_health(port),
    }
    checks["required_ok"] = bool(
        node["major_ok"] and checks["npm"]["ok"]
        and checks["conda"]["ok"] and checks["ffmpeg"]["ok"])
    if not node["major_ok"]:
        checks["hint"] = ("Node 24가 선택되지 않았습니다. 로그인 셸 PATH가 다른 Node를 "
                          "잡는 경우가 많습니다. `bash scripts/setup.sh`가 nvm/fnm으로 "
                          "자동 선택을 시도하며, 실패하면 node 경로와 버전을 함께 보고하세요.")
    return checks


def main(argv=None):
    port = int(argv[0]) if argv else 8770
    checks = diagnose(port)
    print(json.dumps(checks, ensure_ascii=False, indent=2))
    return 0 if checks["required_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
