#!/usr/bin/env python3
"""원고 JSON -> CapCut draft (draft_content.json) exporter.

목표 아키텍처: lee 요구사항 분석 -> 에이전트가 편집 프로젝트를 직접 조작
-> 시각 프리뷰 확인/조정 -> 렌더링. 이 스크립트는 원고 JSON(단일 진실)을
CapCut 데스크톱에서 열어 손으로 다듬을 수 있는 draft로 내보낸다.

사용법:
  pip install pycapcut==0.0.4
  python3 scripts/export_capcut.py examples/ram-v6.json \
    "$HOME/Movies/CapCut/User Data/Projects/com.lveditor.draft/ram-v6"

중요:
  - pyCapCut 0.0.4는 draft 안에 미디어의 절대 경로를 저장한다. 따라서
    최종 draft가 놓일 위치에서 직접 생성해야 한다. 생성한 폴더만 다른
    위치로 복사하면 미디어 경로가 깨질 수 있다. 위치를 바꿔야 하면 새
    최종 위치에서 다시 생성하는 것이 기본 절차다.
  - 원고의 media.src, 오디오 파일 경로인 bgm, SFX 이름은 모두
    reels-pipeline/public/ 아래의 상대 경로만 허용한다. 절대 경로,
    ``..``, 허용 루트 밖을 가리키는 심볼릭 링크는 거부한다.
  - 새 draft는 같은 부모 폴더의 임시 폴더에서 완성한 뒤 교체한다.
    검증·복사·생성 중 실패하면 기존 정상 draft를 덮어쓰지 않는다.
  - 출력 위치는 기본적으로 신규 경로만 허용한다. 이미 있는 폴더는
    이 exporter가 만든 draft(소유 식별 파일 보유)이고 명시적 교체
    옵션(--replace / replace_existing=True)을 준 경우에만 교체한다.
    임의의 기존 폴더(사용자 편집 draft 포함)는 삭제하지 않는다.
    생성 도중 출력 위치가 새로 생기거나 다른 폴더로 바뀌면 최종 교체
    단계에서 다시 검사해 실패하고, 그 폴더를 그대로 보존한다.
  - bgm은 유효한 오디오 상대 경로이거나, 미사용 설정
    (null 또는 {"mode": "none"|"external", "note": "..."})이어야 한다.
    그 외 값(잘못된 확장자·경로 탈출·설명 문자열 등)은 실패한다.

주의: CapCut 최신 버전은 draft를 암호화할 수 있어 템플릿 재읽기는 제한될 수
있고, 생성 draft 열기/내보내기는 CapCut 데스크톱에서 실기기로 검증해야 한다.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path, PureWindowsPath
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
ASSET_ROOT = ROOT / "public"
SEC = 1_000_000
AUDIO_SUFFIXES = {".aac", ".flac", ".m4a", ".mp3", ".ogg", ".wav"}
EXPORTER_MARKER = ".jarvis-capcut-exporter.json"
EXPORTER_ID = "jarvis-content-studio/export_capcut"
TRANSITION_MAP = {  # 우리 전환 문법 -> CapCut 전환 이름(근사)
    "flash": "Flash", "glitch": "Signal_Glitch_2", "slide": "Corner_Slide",
    "zoom-punch": "Snap_Zoom", "whip": "Whip_Tear",
}


class AssetExportError(ValueError):
    """원고 에셋이나 draft 출력 위치가 안전 조건을 만족하지 못할 때."""


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def resolve_asset(ref: Any, asset_root: Path, context: str) -> Path:
    """원고의 상대 에셋 경로를 허용 루트 안의 실제 파일로 해석한다.

    ``Path.resolve()``를 거치므로 루트 안의 심볼릭 링크가 밖을 가리키는
    경우도 최종 경로 기준으로 거부된다. 반대로 루트 안을 가리키는
    심볼릭 링크는 허용한다.
    """
    if not isinstance(ref, str) or not ref.strip():
        raise AssetExportError(f"{context}: 에셋 경로가 비어 있습니다: {ref!r}")
    if "\x00" in ref or "\\" in ref:
        raise AssetExportError(
            f"{context}: 에셋 경로는 '/'를 쓰는 상대 경로여야 합니다: {ref!r}"
        )

    windows_ref = PureWindowsPath(ref)
    posix_ref = Path(ref)
    if posix_ref.is_absolute() or windows_ref.is_absolute() or windows_ref.drive:
        raise AssetExportError(f"{context}: 절대 경로는 허용하지 않습니다: {ref!r}")
    if ".." in posix_ref.parts:
        raise AssetExportError(
            f"{context}: '..'가 포함된 에셋 경로는 허용하지 않습니다: {ref!r}"
        )

    root = asset_root.resolve()
    candidate = (root / posix_ref).resolve()
    if not candidate.is_relative_to(root):
        raise AssetExportError(
            f"{context}: 허용된 에셋 루트({root}) 밖의 경로입니다: {ref!r}"
        )
    if not candidate.is_file():
        raise AssetExportError(f"{context}: 에셋 파일을 찾을 수 없습니다: {ref!r}")
    return candidate


class AssetStager:
    """에셋을 임시 draft 폴더에 내용 해시 기반 고유명으로 복사한다."""

    def __init__(self, asset_root: Path, temp_assets: Path, final_assets: Path):
        self.asset_root = asset_root
        self.temp_assets = temp_assets
        self.final_assets = final_assets
        self.path_map: dict[str, str] = {}
        self.manifest: list[dict[str, Any]] = []
        self._staged_by_digest: dict[tuple[str, str], Path] = {}

    def stage(self, ref: Any, context: str) -> str:
        source = resolve_asset(ref, self.asset_root, context)
        digest = _sha256_file(source)
        digest_key = (digest, source.suffix.lower())

        already_staged = self._staged_by_digest.get(digest_key)
        if already_staged is not None:
            return str(already_staged)

        stem = re.sub(r"[^\w-]+", "-", source.stem, flags=re.UNICODE).strip("-")
        stem = (stem or "asset")[:80]
        staged_name = f"{stem}-{digest[:16]}{source.suffix}"
        destination = self.temp_assets / staged_name

        if destination.exists():
            # 64비트 접두 해시 충돌이거나 같은 이름의 다른 내용이 이미
            # 있는 경우다. 조용히 재사용하지 않고 명시적으로 실패한다.
            if _sha256_file(destination) != digest:
                raise AssetExportError(
                    f"{context}: 에셋 고유명 충돌이 발생했습니다: {staged_name}"
                )
        else:
            shutil.copyfile(source, destination)
            if _sha256_file(destination) != digest:
                destination.unlink(missing_ok=True)
                raise AssetExportError(
                    f"{context}: 복사한 에셋의 해시가 원본과 다릅니다: {ref!r}"
                )

        self._staged_by_digest[digest_key] = destination
        self.path_map[str(destination)] = str(self.final_assets / staged_name)
        self.manifest.append(
            {
                "source_ref": ref,
                "staged_name": staged_name,
                "sha256": digest,
                "bytes": source.stat().st_size,
            }
        )
        return str(destination)


def _rewrite_string(value: str, path_map: dict[str, str], counts: dict[str, int]) -> str:
    for temporary, final in path_map.items():
        if value == temporary:
            counts[temporary] += 1
            return final
        if value.startswith(temporary + "/"):
            counts[temporary] += 1
            return final + value[len(temporary):]
    return value


def _rewrite_value(value: Any, path_map: dict[str, str], counts: dict[str, int]) -> Any:
    if isinstance(value, str):
        return _rewrite_string(value, path_map, counts)
    if isinstance(value, list):
        return [_rewrite_value(item, path_map, counts) for item in value]
    if isinstance(value, dict):
        return {key: _rewrite_value(item, path_map, counts) for key, item in value.items()}
    return value


def rewrite_draft_paths(draft_path: Path, path_map: dict[str, str], temp_dir: Path) -> None:
    """임시 폴더 절대 경로를 최종 draft 절대 경로로 바꾸고 검증한다.

    pyCapCut가 예상과 다른 경로 표현을 저장해 교체 대상을 찾지 못하면,
    깨진 draft를 게시하지 않고 실패한다.
    """
    if not path_map:
        return
    try:
        draft = json.loads(draft_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise AssetExportError(f"생성된 draft JSON을 읽을 수 없습니다: {exc}") from exc

    counts = {temporary: 0 for temporary in path_map}
    rewritten = _rewrite_value(draft, path_map, counts)
    missing = [temporary for temporary, count in counts.items() if count == 0]
    if missing:
        names = ", ".join(Path(path).name for path in missing)
        raise AssetExportError(
            "draft 안에서 스테이징된 에셋 경로를 찾지 못해 최종 경로로 "
            f"재작성할 수 없습니다: {names}"
        )

    serialized = json.dumps(rewritten, ensure_ascii=False, indent=2)
    if str(temp_dir) in serialized:
        raise AssetExportError("draft 안에 임시 폴더 경로가 남아 있습니다.")

    replacement = draft_path.with_suffix(".json.tmp")
    replacement.write_text(serialized + "\n", encoding="utf-8")
    replacement.replace(draft_path)


def _is_exporter_owned(final: Path) -> bool:
    marker = final / EXPORTER_MARKER
    try:
        data = json.loads(marker.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    return isinstance(data, dict) and data.get("exporter") == EXPORTER_ID


def _directory_identity(path: Path) -> tuple[int, int] | None:
    """폴더 동일성 토큰(장치+inode). 없거나 폴더가 아니면 None."""
    try:
        stat = path.lstat()
    except FileNotFoundError:
        return None
    if path.is_symlink() or not path.is_dir():
        return None
    return (stat.st_dev, stat.st_ino)


def _prepare_final_out(
    outdir: str | Path, asset_root: Path, replace_existing: bool = False
) -> tuple[Path, tuple[int, int] | None]:
    """출력 위치를 검증하고 (최종 경로, 초기 동일성 토큰)을 반환한다.

    토큰이 None이면 시작 시점에 없던 신규 경로, 아니면 교체가 허용된
    기존 exporter draft의 동일성이다. 최종 교체 단계에서 이 토큰과
    대조해 생성 도중 생기거나 바뀐 폴더를 삭제하지 않는다.
    """
    requested = Path(outdir).expanduser()
    if requested.name in {"", ".", ".."}:
        raise AssetExportError(f"draft 출력 폴더 이름이 올바르지 않습니다: {outdir!r}")
    if not requested.is_absolute():
        requested = Path.cwd() / requested

    parent = requested.parent
    parent.mkdir(parents=True, exist_ok=True)
    final = parent.resolve() / requested.name

    resolved_asset_root = asset_root.resolve()
    if final == resolved_asset_root or final.is_relative_to(resolved_asset_root):
        raise AssetExportError("draft 출력 폴더는 에셋 루트 안에 만들 수 없습니다.")
    if resolved_asset_root.is_relative_to(final):
        raise AssetExportError("draft 출력 폴더가 에셋 루트를 포함할 수 없습니다.")
    if final.is_symlink():
        raise AssetExportError("draft 출력 위치가 심볼릭 링크입니다. 실제 폴더를 지정하세요.")
    if final.exists() and not final.is_dir():
        raise AssetExportError("draft 출력 위치에 폴더가 아닌 파일이 이미 있습니다.")
    identity = _directory_identity(final)
    if final.exists():
        if not replace_existing:
            raise AssetExportError(
                "draft 출력 폴더가 이미 있습니다. 기본은 신규 경로만 허용합니다. "
                f"기존 exporter draft를 교체하려면 명시적 교체 옵션을 주세요: {final}"
            )
        if not _is_exporter_owned(final):
            raise AssetExportError(
                "기존 폴더에 exporter 소유 식별 파일이 없어 교체하지 않습니다. "
                f"사용자 파일 보호를 위해 신규 경로를 지정하세요: {final}"
            )
    return final, identity


def _publish_directory(
    temp_dir: Path,
    final: Path,
    replace_existing: bool = False,
    expected_identity: tuple[int, int] | None = None,
) -> None:
    """완성된 임시 draft를 최종 위치에 게시한다.

    초기 검증 이후 생성 도중 출력 위치가 새로 생기거나 다른 폴더로
    바뀌었으면 삭제하지 않고 실패한다. 교체가 허용된 기존 draft도
    동일성 토큰과 소유 식별이 초기 상태와 같을 때만 교체한다.
    """
    if expected_identity is None:
        # 시작 시점에 없던 신규 경로다. 그 사이 무엇이든 생겼으면
        # 명시적 교체 옵션이 있어도 건드리지 않는다.
        if final.is_symlink() or final.exists():
            raise AssetExportError(
                "draft 생성 도중 출력 위치가 새로 생겼습니다. "
                f"사용자 파일 보호를 위해 교체하지 않습니다: {final}"
            )
        try:
            os.rename(temp_dir, final)
        except OSError as exc:
            # 검사와 rename 사이 경쟁에서도 비어 있지 않은 기존 폴더는
            # rename이 거부하므로 삭제 없이 실패로 바꿔 알린다.
            raise AssetExportError(
                f"draft 출력 위치가 생성 도중 바뀌어 게시하지 않았습니다: {final}"
            ) from exc
        return

    if not replace_existing:
        raise AssetExportError(
            "기존 draft 교체 권한이 없어 게시하지 않습니다: " f"{final}"
        )
    if (
        _directory_identity(final) != expected_identity
        or not _is_exporter_owned(final)
    ):
        raise AssetExportError(
            "draft 생성 도중 출력 위치의 폴더가 바뀌었습니다. "
            f"사용자 파일 보호를 위해 교체하지 않습니다: {final}"
        )

    backup = Path(tempfile.mkdtemp(prefix=f".{final.name}.backup-", dir=final.parent))
    backup.rmdir()
    os.rename(final, backup)
    try:
        if (
            _directory_identity(backup) != expected_identity
            or not _is_exporter_owned(backup)
        ):
            raise AssetExportError(
                "교체 직전 출력 폴더 동일성이 달라 게시를 중단했습니다: "
                f"{final}"
            )
        if final.is_symlink() or final.exists():
            raise AssetExportError(
                "draft 교체 도중 출력 위치가 새로 생겼습니다. "
                f"사용자 파일 보호를 위해 교체하지 않습니다: {final}"
            )
        os.rename(temp_dir, final)
    except Exception:
        # 원래 폴더를 되돌릴 수 있을 때만 복원한다. 그 사이 새 폴더가
        # 생겼다면 둘 다 보존하고 백업 위치를 오류에 남긴다.
        if not final.exists() and not final.is_symlink():
            os.rename(backup, final)
        else:
            raise AssetExportError(
                "draft 교체에 실패했고 기존 draft를 "
                f"{backup}에 보존했습니다. 출력 위치를 확인하세요: {final}"
            )
        raise
    shutil.rmtree(backup)


def _scene_title(scene: dict[str, Any]) -> str:
    if scene.get("hook"):
        return " ".join(scene["hook"]["lines"])
    if scene.get("tier"):
        return f"{scene['tier']['ram']} → {scene['tier']['model']}"
    if scene.get("grid"):
        return scene["grid"].get("title", "그리드 컷")
    if scene.get("cta"):
        return f"댓글에 '{scene['cta']['keyword']}'"
    if scene.get("counter"):
        return f"{scene['counter']['to']}{scene['counter']['suffix']}"
    if scene.get("chart"):
        return scene["chart"]["title"]
    if scene.get("terminal"):
        return scene["terminal"]["title"]
    if scene.get("warning"):
        return scene["warning"]["title"]
    if scene.get("compare"):
        return scene["compare"]["verdict"]
    return ""


def _sfx_ref(cue: Any, context: str) -> str:
    if not isinstance(cue, dict):
        raise AssetExportError(f"{context}: SFX 큐 형식이 올바르지 않습니다: {cue!r}")
    name = cue.get("name")
    if (
        not isinstance(name, str)
        or not name
        or name in {".", ".."}
        or "/" in name
        or "\\" in name
        or "\x00" in name
    ):
        raise AssetExportError(f"{context}: SFX 이름이 올바르지 않습니다: {name!r}")
    return f"sfx/{name}.wav"


def _bgm_plan(proj: dict[str, Any]) -> tuple[str, str | None]:
    """bgm 값을 (종류, 값)으로 구분한다. 애매한 값은 조용히 넘기지 않는다.

    - 없음/None, {"mode": "none"|"external", "note": ...}: 미사용
    - 오디오 확장자 문자열: 에셋 루트 안 상대 경로로 검증 후 사용
    - 그 외 전부(잘못된 확장자, 설명 문자열, 숫자 등): 실패
    """
    if "bgm" not in proj or proj["bgm"] is None:
        return ("none", None)
    bgm = proj["bgm"]
    if isinstance(bgm, dict):
        mode = bgm.get("mode")
        if mode in {"none", "external"}:
            note = bgm.get("note")
            return ("none", note if isinstance(note, str) else None)
        raise AssetExportError(
            f'bgm 미사용 설정은 {{"mode": "none"|"external"}} 형식이어야 합니다: {bgm!r}'
        )
    if isinstance(bgm, str):
        if Path(bgm).suffix.lower() not in AUDIO_SUFFIXES:
            raise AssetExportError(
                "bgm은 유효한 오디오 파일 경로이거나 미사용 설정"
                f'(null 또는 {{"mode": "external", "note": "..."}})이어야 합니다: {bgm!r}'
            )
        return ("file", bgm)
    raise AssetExportError(f"bgm 값 형식이 올바르지 않습니다: {bgm!r}")


def export_project(
    proj: dict[str, Any],
    outdir: str | Path,
    *,
    asset_root: Path = ASSET_ROOT,
    cc: Any = None,
    source_name: str | None = None,
    replace_existing: bool = False,
) -> Path:
    """원고를 CapCut draft로 내보내고 최종 폴더를 반환한다."""
    if cc is None:
        import pycapcut as cc  # 지연 import: 경로 검증 테스트에 불필요하다.

    bgm_kind, bgm_value = _bgm_plan(proj)
    final, expected_identity = _prepare_final_out(
        outdir, asset_root, replace_existing
    )
    temp_dir = Path(tempfile.mkdtemp(prefix=f".{final.name}.tmp-", dir=final.parent))
    try:
        temp_assets = temp_dir / "assets"
        temp_assets.mkdir()
        stager = AssetStager(asset_root, temp_assets, final / "assets")

        script = cc.ScriptFile(1080, 1920, fps=30)
        script.add_track(cc.TrackType.video, "main")
        script.add_track(cc.TrackType.text, "title")
        script.add_track(cc.TrackType.text, "caption")
        script.add_track(cc.TrackType.audio, "sfx")
        script.add_track(cc.TrackType.audio, "bgm")

        t = 0.0
        for i, scene in enumerate(proj["scenes"]):
            dur = float(scene["dur"])
            timerange = cc.Timerange(int(t * SEC), int(dur * SEC))

            media = scene.get("media")
            if media is not None and (
                not isinstance(media, dict) or not media.get("src")
            ):
                raise AssetExportError(
                    f"장면 {i + 1} media에 유효한 src가 없습니다: {media!r}"
                )
            if media:
                staged = stager.stage(media["src"], f"장면 {i + 1} media.src")
                segment = cc.VideoSegment(staged, timerange)
                transition = TRANSITION_MAP.get(scene.get("transition", ""))
                if transition and hasattr(cc.TransitionType, transition):
                    try:
                        segment.add_transition(getattr(cc.TransitionType, transition))
                    except Exception:
                        pass
                script.add_segment(segment, "main")
            else:
                title = _scene_title(scene)
                if title:
                    script.add_segment(cc.TextSegment(title, timerange), "title")

            # 자막 트랙 (편집 가능 텍스트로 유지)
            script.add_segment(cc.TextSegment(scene["caption"], timerange), "caption")

            for cue_index, cue in enumerate(scene.get("sfx", [])):
                context = f"장면 {i + 1} SFX {cue_index + 1}"
                staged = stager.stage(_sfx_ref(cue, context), context)
                material = cc.AudioMaterial(staged)
                audio_range = cc.Timerange(
                    int((t + float(cue["at"])) * SEC), int(material.duration)
                )
                script.add_segment(cc.AudioSegment(material, audio_range), "sfx")
            t += dur

        if bgm_kind == "file":
            staged = stager.stage(bgm_value, "bgm")
            material = cc.AudioMaterial(staged)
            script.add_segment(
                cc.AudioSegment(
                    material,
                    cc.Timerange(0, min(int(t * SEC), int(material.duration))),
                    volume=0.25,
                ),
                "bgm",
            )

        draft_path = temp_dir / "draft_content.json"
        script.dump(str(draft_path))
        rewrite_draft_paths(draft_path, stager.path_map, temp_dir)

        meta = {
            "draft_name": final.name,
            "draft_id": proj.get("id", final.name),
            "tm_duration": int(t * SEC),
            "source_manuscript": source_name,
            "bgm": (
                {"mode": "file", "ref": bgm_value}
                if bgm_kind == "file"
                else {"mode": "none", "note": bgm_value}
            ),
            "assets": stager.manifest,
        }
        (temp_dir / EXPORTER_MARKER).write_text(
            json.dumps({"exporter": EXPORTER_ID, "version": 1}) + "\n",
            encoding="utf-8",
        )
        (temp_dir / "draft_meta_info.json").write_text(
            json.dumps(meta, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        _publish_directory(
            temp_dir, final,
            replace_existing=replace_existing,
            expected_identity=expected_identity,
        )
    except Exception:
        if temp_dir.exists():
            shutil.rmtree(temp_dir)
        raise

    print(f"CapCut draft 생성: {final} (컷 {len(proj['scenes'])}개, {t:.1f}s)")
    print(
        "pyCapCut가 미디어 절대 경로를 저장하므로 이 폴더를 다른 위치로 "
        "복사하지 마세요. 위치를 바꿀 때는 새 최종 위치에서 다시 생성하세요."
    )
    return final


def main(src: str, outdir: str, replace_existing: bool = False) -> None:
    proj = json.loads(Path(src).read_text(encoding="utf-8"))
    export_project(
        proj, outdir, source_name=Path(src).name,
        replace_existing=replace_existing,
    )


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--replace"]
    if len(args) != 2:
        print(__doc__)
        sys.exit(1)
    try:
        main(args[0], args[1], replace_existing="--replace" in sys.argv[1:])
    except AssetExportError as exc:
        print(f"CapCut draft 생성 실패: {exc}", file=sys.stderr)
        sys.exit(2)
