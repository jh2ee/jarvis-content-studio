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
  최종 MP4 렌더/loudnorm, 운영 복구, 게시 gate는 여기서 검증하지 않는다.
  approvals.publish가 approved인 manifest는 저장 자체를 거부한다.
"""
import hashlib
import importlib.util
import json
import os
import pathlib
import re
import threading
from datetime import datetime, timedelta, timezone

ROOT = pathlib.Path(__file__).resolve().parent
SEED = ROOT / "poc-ab" / "manifest-poc.json"
DEFAULT_SANDBOX = ROOT.parent / "studio-data" / "manifest-sandbox"
KST = timezone(timedelta(hours=9))
_LOCK = threading.Lock()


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
    def __init__(self, root=None, seed=SEED):
        env = os.environ.get("STUDIO_MANIFEST_SANDBOX")
        self.root = pathlib.Path(root or env or DEFAULT_SANDBOX)
        self.seed = pathlib.Path(seed)
        self.current_path = self.root / "current.json"
        self.redo_path = self.root / "redo-stack.json"
        self.revisions_dir = self.root / "revisions"
        self.preview_dir = self.root / "preview"
        self.export_dir = self.root / "export"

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
            return {"manifest": manifest,
                    "revision": manifest["revision"]["id"],
                    "parent_id": manifest["revision"].get("parent_id"),
                    "can_undo": self._load_snapshot(
                        manifest["revision"].get("parent_id")) is not None,
                    "can_redo": redo_revision is not None,
                    "redo_revision": redo_revision,
                    "manifest_sha256": _sha256(self.current_path),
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
