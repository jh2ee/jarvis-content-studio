#!/usr/bin/env python3
"""로컬 샌드박스 manifest 편집 저장소 (A안 UI 연결 1차).

기존 studio UI가 편집 -> manifest 저장 -> preview -> undo/재열기 ->
동일 revision export를 실제로 수행할 수 있게 하는 최소 백엔드다.

- seed: poc-ab/manifest-poc.json (원본은 건드리지 않는다)
- 저장마다 새 revision 스냅샷을 남기고 parent_id로 연결한다.
- undo는 parent 스냅샷으로 되돌리고 redo 스택(redo-stack.json)에
  되돌린 revision을 쌓는다. redo는 스택 맨 위 revision의 parent_id가
  현재 revision과 일치할 때만 수행한다. undo 뒤 새 저장이 생기면
  redo 스택을 비워 옛 가지로의 redo를 무효화한다.
- base_revision이 현재 revision과 다르면 저장/undo/redo를 거부한다(409).
  preview/export도 요청 revision이 현재 revision과 같을 때만 수행해
  "동일 revision" 보장을 fail-closed로 유지한다.
- export는 HyperFrames composition(index.html+자산) export다.
- final_export는 동일 revision composition을 HyperFrames CLI로 실제
  렌더해 원본(raw) MP4를 만들고, 어댑터 loudnorm 2-pass
  (-14.0±0.5 LUFS, TP ≤ -1.0 dBTP)를 통과한 최종 MP4만
  final/final-<revision>-<final_sha256 앞 12자>.mp4 불변 이름으로
  설치한다(고정 final.mp4 URL은 다른 탭의 새 설치와 섞일 수 있어
  새 export에는 쓰지 않는다). 렌더·probe·loudnorm 중 어느 단계든
  실패하거나 렌더 도중 현재 revision이 바뀌면 설치하지 않으므로
  마지막 정상 최종본(불변 파일+sidecar 쌍)은 그대로 보존된다.
  제공 경로는 sidecar revision이 현재 revision과 같을 때만 열고,
  다르면 409로 막아 구버전 라벨에 새 파일이 섞이지 않게 한다.
  렌더 CLI 성공 stdout/stderr는 revision+raw SHA와 함께 내용 해시를
  이름에 박은 final/render-log-<revision>-<raw_sha256 앞 12자>-
  <로그 내용 sha256 앞 12자>.json에 실행별로 보존한다. 같은
  revision+raw 재export가 이전 로그를 덮어쓰지 않으며, 최종본
  sidecar에는 그 실행 로그 파일명과 전체 해시를 연결한다.
  운영 복구와 게시 gate는 여기서 검증하지 않는다.
  approvals.publish가 approved인 manifest는 저장 자체를 거부한다.
"""
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import shlex
import subprocess
import tempfile
import threading
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent
SEED = ROOT / "poc-ab" / "manifest-poc.json"
DEFAULT_SANDBOX = ROOT.parent / "studio-data" / "manifest-sandbox"
KST = timezone(timedelta(hours=9))
_LOCK = threading.Lock()
_FINAL_LOCK = threading.Lock()
# 최종 렌더 CLI는 버전을 고정한다. 다른 실행 경로가 필요하면
# STUDIO_HYPERFRAMES_CMD(예: "node /path/plugin-cli.mjs")로 바꾼다.
DEFAULT_HYPERFRAMES_CMD = ["npx", "--yes", "hyperframes@0.10.84"]


class SandboxError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _load_adapter():
    spec = importlib.util.spec_from_file_location(
        "hyperframes_adapter", ROOT / "poc-ab" / "hyperframes_adapter.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _sha256(path):
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()


def _atomic_write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)


class ManifestSandbox:
    def __init__(self, root=None, seed=SEED, renderer=None):
        env = os.environ.get("STUDIO_MANIFEST_SANDBOX")
        self.root = pathlib.Path(root or env or DEFAULT_SANDBOX)
        self.seed = pathlib.Path(seed)
        # renderer(composition_dir, raw_path): 테스트에서 실제 CLI 렌더를
        # 대체하는 seam. None이면 HyperFrames CLI로 렌더한다.
        self.renderer = renderer
        self.current_path = self.root / "current.json"
        self.redo_path = self.root / "redo-stack.json"
        self.revisions_dir = self.root / "revisions"
        self.preview_dir = self.root / "preview"
        self.export_dir = self.root / "export"
        self.final_composition_dir = self.root / "final-composition"
        self.final_dir = self.root / "final"
        self.final_path = self.final_dir / "final.mp4"

    # -- 상태 -------------------------------------------------------------
    def _ensure_seeded(self):
        if self.current_path.is_file():
            return
        if not self.seed.is_file():
            raise SandboxError(f"seed manifest 없음: {self.seed}", 503)
        manifest = json.loads(self.seed.read_text())
        _atomic_write_json(self.revisions_dir / f"{manifest['revision']['id']}.json",
                           manifest)
        _atomic_write_json(self.current_path, manifest)

    # -- redo 스택 ----------------------------------------------------------
    def _read_redo_stack(self):
        """redo 스택을 읽는다. 파일이 없으면 빈 스택, 형식이 깨졌으면
        빈 스택으로 취급하지 않고 fail-closed로 중단한다."""
        try:
            stack = json.loads(self.redo_path.read_text())
        except FileNotFoundError:
            return []
        except (OSError, ValueError) as e:
            raise SandboxError(f"redo 스택을 읽을 수 없습니다: {e}", 500)
        if not isinstance(stack, list) or not all(
                isinstance(r, str) and self._REV_RE.match(r) and ".." not in r
                for r in stack):
            raise SandboxError("redo 스택 형식이 잘못됐습니다", 500)
        return stack

    def _write_redo_stack(self, stack):
        _atomic_write_json(self.redo_path, stack)

    def _load_snapshot(self, revision):
        """스냅샷을 읽고 파일명과 revision id가 일치하는지 검증한다.
        없거나 어긋나면 None을 반환한다(호출 쪽에서 409로 거부)."""
        if not revision:
            return None
        snapshot = self.revisions_dir / f"{revision}.json"
        try:
            manifest = json.loads(snapshot.read_text())
        except (OSError, ValueError):
            return None
        if manifest.get("revision", {}).get("id") != revision:
            return None
        return manifest

    def _validated_redo_target(self, cur_rev, stack=None):
        """지금 redo할 수 있는 revision만 반환한다.

        스택 맨 위 revision 스냅샷이 존재하고 그 parent_id가 현재
        revision과 일치해야 한다. 새 저장으로 가지가 갈렸거나 스택이
        변조된 경우 None이라 redo가 409로 거부된다."""
        if stack is None:
            stack = self._read_redo_stack()
        if not stack:
            return None
        target = self._load_snapshot(stack[-1])
        if target is None or \
                target["revision"].get("parent_id") != cur_rev:
            return None
        return stack[-1]

    def current(self):
        with _LOCK:
            self._ensure_seeded()
            manifest = json.loads(self.current_path.read_text())
            history = sorted(p.stem for p in self.revisions_dir.glob("*.json"))
            redo_revision = self._validated_redo_target(
                manifest["revision"]["id"])
            final_info, last_good = self._final_info(
                manifest["revision"]["id"])
            return {"manifest": manifest,
                    "revision": manifest["revision"]["id"],
                    "parent_id": manifest["revision"].get("parent_id"),
                    "can_undo": self._load_snapshot(
                        manifest["revision"].get("parent_id")) is not None,
                    "can_redo": redo_revision is not None,
                    "redo_revision": redo_revision,
                    "manifest_sha256": _sha256(self.current_path),
                    "final": final_info,
                    "last_good_final": last_good,
                    "history": history,
                    "sandbox": str(self.root)}

    # -- 편집/저장 ----------------------------------------------------------
    def save(self, manifest, base_revision):
        with _LOCK:
            self._ensure_seeded()
            current = json.loads(self.current_path.read_text())
            cur_rev = current["revision"]["id"]
            if base_revision != cur_rev:
                raise SandboxError(
                    f"base_revision 불일치: 요청 {base_revision!r} != 현재 {cur_rev!r} "
                    "(재열기 후 다시 편집하세요)", 409)
            if not isinstance(manifest, dict):
                raise SandboxError("manifest는 JSON 객체여야 합니다")
            if manifest.get("project", {}).get("id") != current["project"]["id"]:
                raise SandboxError("project.id 변경은 샌드박스에서 허용하지 않습니다")
            if manifest.get("approvals", {}).get("publish") == "approved":
                raise SandboxError(
                    "publish approved manifest는 샌드박스 UI로 저장하지 않습니다", 403)
            # 어댑터는 caption.text가 아니라 words를 렌더한다. 둘이 어긋난
            # 저장은 preview와 편집 내용이 달라지므로 fail-closed로 막는다.
            for cap in manifest.get("captions", []):
                joined = " ".join(w.get("text", "") for w in cap.get("words", []))
                if cap.get("text") != joined:
                    raise SandboxError(
                        f"caption {cap.get('id')}: text와 words 불일치 "
                        f"({cap.get('text')!r} != {joined!r}), 저장 중단", 422)
            adapter = _load_adapter()
            errors = (adapter.schema_errors(manifest)
                      + adapter.validate(manifest)
                      + adapter.poc_gate(manifest))
            if errors:
                raise SandboxError(f"manifest 검증 실패, 저장 중단: {errors}", 422)
            n = 1
            while (self.revisions_dir / f"rev-ui-{n:04d}.json").exists():
                n += 1
            new_rev = f"rev-ui-{n:04d}"
            manifest = json.loads(json.dumps(manifest))  # 깊은 복사
            manifest["revision"] = {
                "id": new_rev, "parent_id": cur_rev,
                "created_at": datetime.now(KST).isoformat(timespec="seconds"),
                "author": "studio-ui"}
            # 새 저장은 새 가지다. undo로 남았던 redo 대상은 더 이상
            # 현재 revision의 자식이 아니므로 스택을 비워 무효화한다.
            # 스택이 깨져 있으면 저장 전에 fail-closed로 중단한다.
            self._read_redo_stack()
            _atomic_write_json(self.revisions_dir / f"{new_rev}.json", manifest)
            self._write_redo_stack([])
            _atomic_write_json(self.current_path, manifest)
            return {"ok": True, "revision": new_rev, "parent_id": cur_rev,
                    "can_redo": False, "redo_revision": None,
                    "manifest_sha256": _sha256(self.current_path)}

    def undo(self, base_revision):
        with _LOCK:
            self._ensure_seeded()
            current = json.loads(self.current_path.read_text())
            cur_rev = current["revision"]["id"]
            if base_revision != cur_rev:
                raise SandboxError(
                    f"undo base_revision 불일치: 요청 {base_revision!r} != 현재 "
                    f"{cur_rev!r} (stale 탭의 undo 거부, 재열기 후 다시 시도하세요)",
                    409)
            parent = current["revision"].get("parent_id")
            manifest = self._load_snapshot(parent)
            if manifest is None:
                raise SandboxError(
                    f"되돌릴 parent revision 스냅샷이 없거나 id가 "
                    f"어긋납니다: {parent!r}", 409)
            stack = self._read_redo_stack()
            _atomic_write_json(self.current_path, manifest)
            if not stack or stack[-1] != cur_rev:
                stack.append(cur_rev)
                self._write_redo_stack(stack)
            return {"ok": True, "revision": manifest["revision"]["id"],
                    "undone_from": cur_rev,
                    "can_redo": True, "redo_revision": cur_rev,
                    "manifest_sha256": _sha256(self.current_path)}

    def redo(self, base_revision):
        with _LOCK:
            self._ensure_seeded()
            current = json.loads(self.current_path.read_text())
            cur_rev = current["revision"]["id"]
            if base_revision != cur_rev:
                raise SandboxError(
                    f"redo base_revision 불일치: 요청 {base_revision!r} != 현재 "
                    f"{cur_rev!r} (stale 탭의 redo 거부, 재열기 후 다시 시도하세요)",
                    409)
            stack = self._read_redo_stack()
            if not stack:
                raise SandboxError(
                    "redo할 revision이 없습니다 (undo 뒤 새 저장이 있었거나 "
                    "이미 최신 revision입니다)", 409)
            target_rev = self._validated_redo_target(cur_rev, stack)
            if target_rev is None:
                raise SandboxError(
                    f"redo 대상 {stack[-1]!r}의 parent가 현재 revision "
                    f"{cur_rev!r}와 일치하지 않습니다 (가지가 갈렸거나 "
                    "스택이 어긋나 redo 거부)", 409)
            manifest = self._load_snapshot(target_rev)
            _atomic_write_json(self.current_path, manifest)
            stack.pop()
            self._write_redo_stack(stack)
            next_redo = self._validated_redo_target(target_rev, stack)
            return {"ok": True, "revision": target_rev,
                    "redone_from": cur_rev,
                    "can_redo": next_redo is not None,
                    "redo_revision": next_redo,
                    "manifest_sha256": _sha256(self.current_path)}

    # -- preview / export ---------------------------------------------------
    def _build(self, revision, out_dir, kind):
        with _LOCK:
            self._ensure_seeded()
            current = json.loads(self.current_path.read_text())
            cur_rev = current["revision"]["id"]
            if revision != cur_rev:
                raise SandboxError(
                    f"{kind} revision 불일치: 요청 {revision!r} != 현재 {cur_rev!r} "
                    "(동일 revision 보장 불가로 중단)", 409)
            adapter = _load_adapter()
            try:
                summary = adapter.build(str(self.current_path), str(out_dir))
            except SystemExit as e:
                raise SandboxError(str(e), 422)
            result = {"ok": True, "kind": kind, "revision": cur_rev,
                      "manifest_sha256": _sha256(self.current_path),
                      "index_html_sha256": _sha256(out_dir / "index.html"),
                      "canvas": {"width": current["canvas"]["width"],
                                 "height": current["canvas"]["height"],
                                 "fps": summary["fps"]},
                      "duration_ms": summary["duration_ms"],
                      "adapter_summary": summary}
            if summary["revision"] != cur_rev or \
                    summary["manifest_sha256"] != result["manifest_sha256"] or \
                    summary["index_html_sha256"] != result["index_html_sha256"]:
                raise SandboxError("build summary 해시/revision 재검증 실패", 500)
            if kind == "export":
                record = {k: result[k] for k in
                          ("kind", "revision", "manifest_sha256",
                           "index_html_sha256")}
                record.update({"export_format": "hyperframes-composition",
                               "publish": "not-approved",
                               "final_mp4": "not-rendered-in-sandbox"})
                _atomic_write_json(out_dir / "export.json", record)
                result["export_record"] = record
            return result

    _REV_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

    def _check_revision_id(self, revision):
        if not isinstance(revision, str) or not self._REV_RE.match(revision) \
                or ".." in revision:
            raise SandboxError(f"잘못된 revision id: {revision!r}", 400)

    def verify_preview(self, revision):
        """기록된 해시와 일치하는 preview index 경로만 반환한다.

        preview를 만든 적 없는 revision이나, 만든 뒤 파일이 바뀐
        revision은 제공하지 않는다(fail-closed).
        """
        self._check_revision_id(revision)
        record_path = self.root / "preview-records" / f"{revision}.json"
        index = self.preview_dir / revision / "index.html"
        try:
            record = json.loads(record_path.read_text())
        except (OSError, ValueError):
            raise SandboxError(
                f"preview {revision} 기록이 없습니다", 404)
        if not index.is_file() or \
                _sha256(index) != record.get("index_html_sha256"):
            raise SandboxError(
                f"preview {revision} 불변 해시 검증 실패, 제공 중단", 500)
        return index

    def preview(self, revision):
        # revision별 불변 경로: preview/<revision>/index.html. 한 번 만든
        # revision preview는 이후 revision preview 생성으로 덮이지 않으며,
        # 기록된 해시와 다르면 fail-closed로 거부한다.
        self._check_revision_id(revision)
        out_dir = self.preview_dir / revision
        record_path = self.root / "preview-records" / f"{revision}.json"
        if record_path.is_file():
            record = json.loads(record_path.read_text())
            self.verify_preview(revision)
            return {"ok": True, "kind": "preview", "revision": revision,
                    "manifest_sha256": record["manifest_sha256"],
                    "index_html_sha256": record["index_html_sha256"],
                    "preview_path": f"{revision}/index.html",
                    "cached": True}
        result = self._build(revision, out_dir, "preview")
        _atomic_write_json(record_path, {
            "revision": revision,
            "manifest_sha256": result["manifest_sha256"],
            "index_html_sha256": result["index_html_sha256"]})
        result["preview_path"] = f"{revision}/index.html"
        result["cached"] = False
        return result

    def export(self, revision):
        return self._build(revision, self.export_dir, "export")

    # -- 최종 MP4 (원본 렌더 + loudnorm) ------------------------------------
    def _render_env(self, home=None):
        """렌더 subprocess 환경.

        - TMPDIR은 시스템 /tmp(작은 tmpfs일 수 있음)가 아니라 샌드박스
          아래에 둔다. HyperFrames 디스크 여유 검사도 이 경로 기준이다.
        - HYPERFRAMES_BROWSER_PATH가 없으면 puppeteer 캐시의
          chrome-headless-shell을 찾아 지정한다. 캐시 폴더 권한 때문에
          CLI가 자체 Chrome 설치를 거부하는 환경에서도 이미 설치된
          브라우저로 렌더할 수 있다. 없으면 CLI 기본 동작(다운로드)에
          맡긴다.
        """
        render_tmp = self.root / "render-tmp"
        render_tmp.mkdir(parents=True, exist_ok=True)
        env = dict(os.environ, TMPDIR=str(render_tmp))
        if not env.get("HYPERFRAMES_BROWSER_PATH"):
            cache = (pathlib.Path(home) if home else pathlib.Path.home()) \
                / ".cache" / "puppeteer" / "chrome-headless-shell"
            candidates = sorted(cache.glob(
                "*/chrome-headless-shell-*/chrome-headless-shell"))
            for candidate in candidates:
                if candidate.is_file() and os.access(candidate, os.X_OK):
                    env["HYPERFRAMES_BROWSER_PATH"] = str(candidate)
                    break
        return env

    # -- 최종본 기록 조회 ---------------------------------------------------
    _FINAL_NAME_RE = re.compile(
        r"^final-(?P<revision>[A-Za-z0-9][A-Za-z0-9._-]*)-"
        r"(?P<sha>[0-9a-f]{12})\.mp4$")
    _RAW_NAME_RE = re.compile(
        r"^raw-(?P<revision>[A-Za-z0-9][A-Za-z0-9._-]*)-"
        r"(?P<sha>[0-9a-f]{12})\.mp4$")

    def _final_records(self):
        """sidecar가 있는 최종본 기록 목록(최신순).

        파일명 revision/SHA 접두사와 sidecar 값이 어긋난 기록은
        제외한다(fail-closed). 전체 해시 검증은 제공 시점에 한다.
        구버전 고정 final.mp4 기록도 읽되, 제공은 현재 revision과
        일치할 때만 허용한다."""
        records = []
        if not self.final_dir.is_dir():
            return records
        for sidecar in self.final_dir.glob("*.mp4.loudness.json"):
            final_name = sidecar.name[:-len(".loudness.json")]
            try:
                record = json.loads(sidecar.read_text())
            except (OSError, ValueError):
                continue
            rev = record.get("manifest_revision")
            final_sha = record.get("final_sha256")
            raw_sha = record.get("raw_sha256")
            raw_name = pathlib.Path(str(record.get("raw_file", ""))).name
            if not isinstance(rev, str) or not self._REV_RE.match(rev) \
                    or ".." in rev:
                continue
            if not (isinstance(final_sha, str)
                    and re.fullmatch(r"[0-9a-f]{64}", final_sha)):
                continue
            if not (isinstance(raw_sha, str)
                    and re.fullmatch(r"[0-9a-f]{64}", raw_sha)):
                continue
            m = self._FINAL_NAME_RE.match(final_name)
            if m:
                if m.group("revision") != rev or \
                        m.group("sha") != final_sha[:12]:
                    continue
            elif final_name != self.final_path.name:
                continue
            rm = self._RAW_NAME_RE.match(raw_name)
            if not rm or rm.group("revision") != rev or \
                    rm.group("sha") != raw_sha[:12]:
                continue
            final_file = self.final_dir / final_name
            raw_file = self.final_dir / raw_name
            if final_file.is_symlink() or not final_file.is_file() \
                    or raw_file.is_symlink() or not raw_file.is_file():
                continue
            try:
                mtime = sidecar.stat().st_mtime
            except OSError:
                continue
            records.append({
                "revision": rev,
                "final_file": final_name,
                "final_sha256": final_sha,
                "raw_file": raw_name,
                "raw_sha256": raw_sha,
                "manifest_sha256": record.get("manifest_sha256"),
                "index_html_sha256": record.get("index_html_sha256"),
                "render_log_file": record.get("render_log_file"),
                "render_log_sha256": record.get("render_log_sha256"),
                "final_measured": record.get("final_measured"),
                "_mtime": mtime,
            })
        records.sort(key=lambda r: r["_mtime"], reverse=True)
        return records

    def _final_info(self, current_revision):
        """현재 revision 최종본과, 다를 경우 마지막 정상본 정보를 분리한다.

        현재 revision과 다른 최종본은 링크를 만들 수 있게 파일명을
        주지 않고 revision/SHA만 알려 UI가 명시적 마지막 정상본으로
        표시하게 한다."""
        records = self._final_records()
        for record in records:
            if record["revision"] == current_revision:
                info = {k: v for k, v in record.items()
                        if not k.startswith("_")}
                return info, None
        if records:
            last = records[0]
            return None, {"revision": last["revision"],
                          "final_sha256": last["final_sha256"],
                          "raw_sha256": last["raw_sha256"]}
        return None, None

    def _render_raw(self, composition_dir, raw_path):
        """composition을 실제 MP4로 렌더하고 실행 로그를 반환한다.

        성공 stdout/stderr를 버리지 않는다. 호출 쪽이 revision+raw
        SHA와 함께 보존한다. 실패하면 SandboxError."""
        if self.renderer is not None:
            try:
                self.renderer(composition_dir, raw_path)
            except SandboxError:
                raise
            except Exception as e:
                raise SandboxError(f"원본 렌더 실패, 최종본 보존: {e}", 503)
            return {"renderer": "injected-seam", "returncode": 0,
                    "stdout": "", "stderr": ""}
        cmd_env = os.environ.get("STUDIO_HYPERFRAMES_CMD", "").strip()
        try:
            base_cmd = shlex.split(cmd_env) if cmd_env \
                else list(DEFAULT_HYPERFRAMES_CMD)
        except ValueError as e:
            raise SandboxError(
                f"STUDIO_HYPERFRAMES_CMD 파싱 실패, 최종본 보존: {e}", 503)
        if not base_cmd:
            raise SandboxError("HyperFrames 렌더 명령이 비어 있습니다", 503)
        try:
            timeout = int(os.environ.get(
                "STUDIO_HYPERFRAMES_RENDER_TIMEOUT_SEC", "1800"))
        except ValueError:
            timeout = 1800
        # --strict: lint 오류면 실패, --no-best-effort: 미디어 누락/미준비면
        # 조용히 빠진 채 렌더하지 않고 실패한다(fail-closed).
        cmd = base_cmd + ["render", "--quality", "delivery",
                          "--format", "mp4", "--strict",
                          "--no-best-effort",
                          "-o", str(raw_path), str(composition_dir)]
        env = self._render_env()
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True,
                                  timeout=timeout, env=env)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise SandboxError(
                f"HyperFrames 렌더 실행 실패, 최종본 보존: {e}", 503)
        if proc.returncode != 0:
            tail = (proc.stdout + proc.stderr).strip()[-1500:]
            raise SandboxError(
                f"HyperFrames 렌더 실패(종료 코드 {proc.returncode}), "
                f"최종본 보존: {tail}", 503)
        return {"renderer": "hyperframes-cli", "command": cmd,
                "returncode": proc.returncode,
                "stdout": proc.stdout, "stderr": proc.stderr}

    def _probe_raw(self, raw_path, canvas, duration_ms):
        """원본 MP4가 manifest 캔버스/길이와 맞는지 ffprobe로 검증한다."""
        try:
            proc = subprocess.run(
                ["ffprobe", "-v", "error", "-show_entries",
                 "stream=codec_type,width,height,avg_frame_rate",
                 "-show_entries", "format=duration",
                 "-of", "json", str(raw_path)],
                capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise SandboxError(f"ffprobe 실행 실패, 최종본 보존: {e}", 503)
        if proc.returncode != 0:
            raise SandboxError(
                "원본 MP4를 ffprobe로 읽을 수 없습니다, 최종본 보존: "
                + proc.stderr.strip()[-500:], 422)
        try:
            info = json.loads(proc.stdout)
            streams = info["streams"]
            video = next(s for s in streams if s["codec_type"] == "video")
            has_audio = any(s["codec_type"] == "audio" for s in streams)
            duration = float(info["format"]["duration"])
            num, _, den = str(video.get("avg_frame_rate", "0/1")).partition("/")
            fps = float(num) / float(den or 1)
        except (ValueError, KeyError, StopIteration, ZeroDivisionError) as e:
            raise SandboxError(
                f"원본 MP4 probe 결과 해석 실패, 최종본 보존: {e}", 422)
        problems = []
        if video.get("width") != canvas["width"] or \
                video.get("height") != canvas["height"]:
            problems.append(
                f"해상도 {video.get('width')}x{video.get('height')} != "
                f"manifest {canvas['width']}x{canvas['height']}")
        if abs(duration * 1000 - duration_ms) > 600:
            problems.append(
                f"길이 {duration:.3f}초 != manifest {duration_ms}ms")
        if canvas.get("fps") and abs(fps - canvas["fps"]) > 0.1:
            problems.append(f"fps {fps:.3f} != manifest {canvas['fps']}")
        if not has_audio:
            problems.append("오디오 스트림 없음 (loudnorm 불가)")
        if problems:
            raise SandboxError(
                "원본 MP4 검증 실패, 최종본 보존: " + "; ".join(problems), 422)
        return {"width": video["width"], "height": video["height"],
                "fps": fps, "duration_sec": duration, "has_audio": True}

    def final_export(self, revision):
        """동일 revision 원본 렌더 -> loudnorm 최종 MP4 설치.

        어느 단계에서 실패해도 기존 불변 최종본+sidecar 쌍은
        건드리지 않는다. 렌더 도중 다른 탭이 새 revision을 저장하면
        설치 직전 재검증에서 409로 중단한다.
        """
        self._check_revision_id(revision)
        with _FINAL_LOCK:
            built = self._build(revision, self.final_composition_dir,
                                "final-export")
            self.final_dir.mkdir(parents=True, exist_ok=True)
            fd, staging_name = tempfile.mkstemp(
                dir=self.final_dir, prefix=".raw-staging-", suffix=".mp4")
            os.close(fd)
            staging = pathlib.Path(staging_name)
            staging.unlink()  # 렌더러가 새 파일로 만들게 한다
            raw_path = None
            try:
                render_log = self._render_raw(
                    self.final_composition_dir, staging)
                if staging.is_symlink() or not staging.is_file() \
                        or staging.stat().st_size == 0:
                    raise SandboxError(
                        "원본 렌더 결과 MP4가 없거나 비어 있습니다, "
                        "최종본 보존", 503)
                probe = self._probe_raw(staging, built["canvas"],
                                        built["duration_ms"])
                raw_sha256 = _sha256(staging)
                # sidecar의 raw_file이 실제 보존 파일과 일치하도록
                # revision+해시 이름으로 먼저 확정한다.
                raw_path = self.final_dir / \
                    f"raw-{revision}-{raw_sha256[:12]}.mp4"
                if raw_path.exists() and _sha256(raw_path) != raw_sha256:
                    raise SandboxError(
                        f"원본 보존 파일 해시 충돌, 최종본 보존: {raw_path}",
                        500)
                os.replace(staging, raw_path)
                # CLI 성공 로그를 revision+raw SHA에 묶어 실행별로
                # 보존한다. 로그 내용 해시를 이름에 박아 같은
                # revision+raw 재export가 이전 로그를 덮어쓰지
                # 않게 한다(내용이 완전히 같으면 같은 파일 재사용).
                # 로그를 남기지 못하면 설치하지 않는다(fail-closed).
                render_log_record = {
                    "revision": revision,
                    "raw_file": raw_path.name,
                    "raw_sha256": raw_sha256,
                    "manifest_sha256": built["manifest_sha256"],
                    "index_html_sha256": built["index_html_sha256"],
                    "created_at": datetime.now(KST).isoformat(
                        timespec="seconds"),
                    "render": render_log,
                }
                render_log_bytes = (
                    json.dumps(render_log_record, ensure_ascii=False,
                               indent=2) + "\n").encode()
                render_log_sha256 = hashlib.sha256(
                    render_log_bytes).hexdigest()
                render_log_name = (
                    f"render-log-{revision}-{raw_sha256[:12]}-"
                    f"{render_log_sha256[:12]}.json")
                render_log_path = self.final_dir / render_log_name
                try:
                    if render_log_path.exists():
                        if render_log_path.is_symlink() or \
                                _sha256(render_log_path) != \
                                render_log_sha256:
                            raise SandboxError(
                                "렌더 CLI 로그 이름 충돌, 최종본 보존: "
                                f"{render_log_name}", 500)
                        # 동일 내용 로그가 이미 있으면 덮어쓰지 않는다.
                    else:
                        _atomic_write_json(render_log_path,
                                           render_log_record)
                        if _sha256(render_log_path) != render_log_sha256:
                            raise SandboxError(
                                "렌더 CLI 로그 해시 불일치, 최종본 보존: "
                                f"{render_log_name}", 500)
                except OSError as e:
                    raise SandboxError(
                        f"렌더 CLI 로그 보존 실패, 최종본 보존: {e}", 500)
                adapter = _load_adapter()
                with _LOCK:
                    # 설치와 저장이 겹치지 않게 잠근 채 현재 revision을
                    # 다시 확인한다. 렌더 중 바뀐 revision의 최종본을
                    # 현재 편집본처럼 설치하지 않는다(fail-closed).
                    self._ensure_seeded()
                    current = json.loads(self.current_path.read_text())
                    if current["revision"]["id"] != revision or \
                            _sha256(self.current_path) != \
                            built["manifest_sha256"]:
                        raise SandboxError(
                            "렌더 도중 현재 revision이 바뀌어 최종 MP4 "
                            "설치를 중단했습니다 (마지막 정상본 보존, "
                            "재열기 후 다시 export하세요)", 409)
                    # 고정 final.mp4에 직접 설치하지 않는다. 고유 staging에
                    # 만든 뒤 revision+SHA 불변 이름으로 옮겨, 다른 탭의
                    # 새 설치가 기존 링크 내용을 바꾸지 못하게 한다.
                    fd, staging_final_name = tempfile.mkstemp(
                        dir=self.final_dir, prefix=".final-staging-",
                        suffix=".mp4")
                    os.close(fd)
                    staging_final = pathlib.Path(staging_final_name)
                    staging_final.unlink()
                    staging_sidecar = self.final_dir / (
                        staging_final.name + ".loudness.json")
                    try:
                        summary = adapter.export_normalized(
                            str(raw_path), str(staging_final),
                            manifest_revision=revision,
                            expected_raw_sha256=raw_sha256,
                            manifest_sha256=built["manifest_sha256"],
                            index_html_sha256=built["index_html_sha256"])
                        final_name = (
                            f"final-{revision}-"
                            f"{summary['final_sha256'][:12]}.mp4")
                        final_dest = self.final_dir / final_name
                        sidecar_dest = self.final_dir / (
                            final_name + ".loudness.json")
                        record = json.loads(
                            staging_sidecar.read_text())
                        record["final_file"] = str(final_dest)
                        # sidecar에 이 설치를 만든 실행 로그의 정확한
                        # 파일명·전체 해시를 연결한다.
                        record["render_log_file"] = render_log_name
                        record["render_log_sha256"] = render_log_sha256

                        def _collision():
                            return SandboxError(
                                "불변 최종본 이름 충돌, 마지막 정상본 "
                                f"보존: {final_name}", 500)

                        def _check_existing_sidecar():
                            try:
                                existing = json.loads(
                                    sidecar_dest.read_text())
                            except (OSError, ValueError):
                                raise _collision()
                            if existing.get("manifest_revision") != \
                                    revision or \
                                    existing.get("final_sha256") != \
                                    summary["final_sha256"] or \
                                    existing.get("raw_sha256") != \
                                    raw_sha256:
                                raise _collision()
                            return existing

                        def _adopt_sidecar_log(existing):
                            # 이미 설치된 최종본 재export에서는 반환
                            # 로그도 sidecar에 연결된 그 로그로 맞춘다.
                            nonlocal render_log_name, render_log_sha256
                            log_name = existing.get("render_log_file")
                            log_sha = existing.get("render_log_sha256")
                            if isinstance(log_name, str) and \
                                    isinstance(log_sha, str):
                                log_path = self.final_dir / \
                                    pathlib.Path(log_name).name
                                if log_path.is_file() and \
                                        not log_path.is_symlink() and \
                                        _sha256(log_path) == log_sha:
                                    render_log_name = log_path.name
                                    render_log_sha256 = log_sha

                        def _write_sidecar_or_cleanup():
                            # final 설치 뒤 sidecar 쓰기가 실패하면
                            # sidecar 없는 orphan final을 남기지 않는다.
                            # 그래야 동일 revision/raw 재시도가 잔여물
                            # 없이 다시 설치할 수 있다. 이전 정상본
                            # (다른 불변 파일+sidecar 쌍)은 건드리지
                            # 않는다.
                            try:
                                _atomic_write_json(sidecar_dest, record)
                            except OSError as e:
                                final_dest.unlink(missing_ok=True)
                                sidecar_dest.unlink(missing_ok=True)
                                pathlib.Path(
                                    str(sidecar_dest) + ".tmp"
                                ).unlink(missing_ok=True)
                                raise SandboxError(
                                    "최종본 sidecar 설치 실패로 새 "
                                    "최종본을 정리했습니다, 마지막 "
                                    f"정상본 보존: {e}", 500)

                        final_exists = os.path.lexists(final_dest)
                        sidecar_exists = os.path.lexists(sidecar_dest)
                        if final_exists and sidecar_exists:
                            # 같은 revision+SHA 재export만 허용한다.
                            if not final_dest.is_file() \
                                    or final_dest.is_symlink() \
                                    or _sha256(final_dest) != \
                                    summary["final_sha256"] \
                                    or not sidecar_dest.is_file() \
                                    or sidecar_dest.is_symlink():
                                raise _collision()
                            _adopt_sidecar_log(_check_existing_sidecar())
                            staging_final.unlink(missing_ok=True)
                            staging_sidecar.unlink(missing_ok=True)
                        elif final_exists:
                            # sidecar 없는 orphan(설치 중 중단 등)은
                            # 해시가 이번 결과와 같을 때만 sidecar를
                            # 붙여 복구하고, 다르면 충돌로 막는다.
                            if not final_dest.is_file() \
                                    or final_dest.is_symlink() \
                                    or _sha256(final_dest) != \
                                    summary["final_sha256"]:
                                raise _collision()
                            _write_sidecar_or_cleanup()
                            staging_final.unlink(missing_ok=True)
                            staging_sidecar.unlink(missing_ok=True)
                        elif sidecar_exists:
                            if not sidecar_dest.is_file() \
                                    or sidecar_dest.is_symlink():
                                raise _collision()
                            existing = _check_existing_sidecar()
                            try:
                                os.replace(staging_final, final_dest)
                            except OSError as e:
                                raise SandboxError(
                                    "최종본 설치 실패, 마지막 정상본 "
                                    f"보존: {e}", 500)
                            _adopt_sidecar_log(existing)
                            staging_sidecar.unlink(missing_ok=True)
                        else:
                            try:
                                os.replace(staging_final, final_dest)
                            except OSError as e:
                                raise SandboxError(
                                    "최종본 설치 실패, 마지막 정상본 "
                                    f"보존: {e}", 500)
                            _write_sidecar_or_cleanup()
                            staging_sidecar.unlink(missing_ok=True)
                    except SystemExit as e:
                        raise SandboxError(
                            f"loudnorm 최종 export 실패, 마지막 정상본 "
                            f"보존: {e}", 422)
                    finally:
                        if staging_final.exists() \
                                or staging_final.is_symlink():
                            staging_final.unlink()
                        if staging_sidecar.exists() \
                                or staging_sidecar.is_symlink():
                            staging_sidecar.unlink()
            finally:
                if staging.exists() or staging.is_symlink():
                    staging.unlink()
            return {"ok": True, "kind": "final-export",
                    "revision": revision,
                    "manifest_sha256": built["manifest_sha256"],
                    "index_html_sha256": built["index_html_sha256"],
                    "canvas": built["canvas"],
                    "duration_ms": built["duration_ms"],
                    "raw_file": raw_path.name,
                    "raw_sha256": raw_sha256,
                    "raw_probe": probe,
                    "final_file": final_name,
                    "render_log_file": render_log_name,
                    "render_log_sha256": render_log_sha256,
                    "final_sha256": summary["final_sha256"],
                    "final_size_bytes": summary["final_size_bytes"],
                    "loudness": {"raw_measured": summary["raw_measured"],
                                 "final_measured":
                                     summary["final_measured"],
                                 "target": summary["target"],
                                 "linear": summary["linear"],
                                 "verdict": summary["verdict"]},
                    "publish": "not-approved"}

    def verify_final_file(self, name):
        """현재 revision과 일치하는 sidecar 해시 검증 파일만 반환한다.

        이름에 박힌 revision/SHA, sidecar revision, 현재 revision이
        모두 같아야 한다. 새 revision 저장 뒤 기존 final/raw URL은
        409로 막으며, 다른 탭이 새 최종본을 설치해도 기존 불변
        파일 내용이 바뀌지 않는다."""
        if not isinstance(name, str) or "/" in name or "\\" in name \
                or name in ("", ".", ".."):
            raise SandboxError(f"잘못된 최종 파일 이름: {name!r}", 400)
        with _LOCK:
            self._ensure_seeded()
            current = json.loads(self.current_path.read_text())
            current_revision = current["revision"]["id"]
        record = None
        expected_sha = None
        for candidate in self._final_records():
            if name == candidate["final_file"]:
                record, expected_sha = candidate, candidate["final_sha256"]
                break
            if name == candidate["raw_file"]:
                record, expected_sha = candidate, candidate["raw_sha256"]
                break
        if record is None:
            raise SandboxError(f"최종 MP4 기록에 없는 파일: {name}", 404)
        if record["revision"] != current_revision:
            raise SandboxError(
                f"최종 MP4 revision 불일치: 파일 {record['revision']!r} "
                f"!= 현재 {current_revision!r} (stale 최종본 제공 중단, "
                "현재 revision으로 다시 export하세요)", 409)
        path = self.final_dir / name
        if path.is_symlink() or not path.is_file() \
                or _sha256(path) != expected_sha:
            raise SandboxError(
                f"최종 MP4 해시 검증 실패, 제공 중단: {name}", 500)
        return path
