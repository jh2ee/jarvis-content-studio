"""Validate and render the same saved reel snapshot; keep the last good MP4."""
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import threading

ACTIVE = set()
LOCK = threading.Lock()
MAX_MANUSCRIPT = 1048576


class ExportError(Exception):
    def __init__(self, message, status=422):
        super().__init__(message)
        self.status = status


def execute(cmd, cwd, timeout):
    try:
        result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired) as e:
        raise ExportError(f"실행할 수 없습니다: {e}", 503) from e
    log = (result.stdout + result.stderr)[-3500:]
    if result.returncode:
        raise ExportError(log or "명령 실행 실패")
    return log


class Snapshot:
    def __init__(self, base, slug, raw):
        self.base = Path(base)
        self.slug = slug
        self.key = (self.base.resolve(), slug)
        self.tmp = None
        self.closed = False
        with LOCK:
            if self.key in ACTIVE:
                raise ExportError("이 프로젝트를 렌더 중입니다.", 409)
            ACTIVE.add(self.key)
        try:
            out = self.base / "out"
            out.mkdir(exist_ok=True)
            self.tmp = tempfile.TemporaryDirectory(prefix=".studio-", dir=out)
            self.path = Path(self.tmp.name, "props.json")
            self.path.write_bytes(raw)
            self.validation_log = execute(
                [sys.executable, "scripts/validate.py", str(self.path)], self.base, 120)
        except Exception:
            self.close()
            raise

    def render(self):
        raw = self.path.with_name("raw.mp4")
        normalized = self.path.with_name("final.mp4")
        cli = self.base / "node_modules" / ".bin" / "remotion"
        render_log = execute([str(cli), "render", "src/index.ts", "studio-project",
                              str(raw), f"--props={self.path}", "--codec=h264", "--crf=19"],
                             self.base, 1300)
        audio_log = execute([sys.executable, "scripts/finish_audio.py", str(raw),
                             str(normalized)], self.base, 300)
        if not normalized.is_file() or not normalized.stat().st_size:
            raise ExportError("정규화된 MP4가 생성되지 않았습니다.")
        os.replace(normalized, self.base / "out" / f"{self.slug}-final.mp4")
        return (self.validation_log + "\n" + render_log + "\n" + audio_log)[-4000:]

    def close(self):
        if not self.closed:
            self.closed = True
            try:
                if self.tmp:
                    self.tmp.cleanup()
            finally:
                with LOCK:
                    ACTIVE.discard(self.key)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


def prepare(base, slug, raw):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}", slug):
        raise ExportError("프로젝트 이름이 올바르지 않습니다.", 400)
    if not 0 < len(raw) <= MAX_MANUSCRIPT:
        raise ExportError("원고는 최대 1MB까지 지원합니다.", 413)
    return Snapshot(base, slug, raw)
