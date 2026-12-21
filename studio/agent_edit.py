"""Validated local project edits. No URLs, arbitrary paths or executable commands."""
import base64
import binascii
import hashlib
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
import tempfile
import copy
import warnings

IMAGE_BYTES = 8 * 1024 * 1024
REVISION = re.compile(r"[a-f0-9]{64}")
SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,59}")
TRANSITIONS = {"hardcut", "hard-cut", "dissolve", "whip", "zoom-punch", "flash", "glitch", "slide", "cut", "none"}


def revision(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def asset_path(root, ident):
    if not isinstance(ident, str) or not REVISION.fullmatch(ident):
        raise ValueError("잘못된 이미지 ID입니다.")
    return Path(root) / "public" / "studio-assets" / (ident + ".png")


def import_image(root, payload):
    from PIL import Image, ImageOps, UnidentifiedImageError
    if not isinstance(payload, str) or len(payload) > 4 * ((IMAGE_BYTES + 2) // 3):
        raise ValueError("PNG/JPEG 파일은 8MiB 이하여야 합니다.")
    try:
        raw = base64.b64decode(payload, validate=True)
        if not 0 < len(raw) <= IMAGE_BYTES:
            raise ValueError()
        with warnings.catch_warnings():
            warnings.simplefilter("error", Image.DecompressionBombWarning)
            with Image.open(BytesIO(raw), formats=("PNG", "JPEG")) as image:
                if image.width * image.height > 20_000_000 or getattr(image, "n_frames", 1) != 1:
                    raise ValueError()
                pixels = ImageOps.exif_transpose(image).convert("RGBA")
                pixels.thumbnail((2160, 2160))
                # Fresh pixel-only image strips EXIF, profiles and other metadata.
                clean = Image.new("RGBA", pixels.size)
                clean.paste(pixels)
                out = BytesIO()
                clean.save(out, format="PNG")
                data = out.getvalue()
    except (ValueError, OSError, binascii.Error, UnidentifiedImageError,
            Image.DecompressionBombWarning, Image.DecompressionBombError) as exc:
        raise ValueError("지원되는 단일 PNG/JPEG 이미지가 아닙니다.") from exc
    ident = hashlib.sha256(data).hexdigest()
    path = asset_path(root, ident)
    write_bytes(path, data)
    return {"asset_id": ident, "src": f"studio-assets/{ident}.png"}


def card_asset(edit, reels, folder):
    ident = edit.get("asset_id")
    asset = asset_path(reels, ident)
    tags, rights = edit.get("asset_tags"), edit.get("asset_rights")
    if edit.get("asset_kind") != "generated" or not asset.is_file():
        raise ValueError("카드 도구는 가져온 AI 생성 이미지만 지원합니다. 실제 캡처는 캡처 슬롯을 사용하세요.")
    if (not isinstance(tags, list) or not 1 <= len(tags) <= 12 or not all(
            isinstance(t, str) and 1 <= len(t.strip()) <= 80 for t in tags)):
        raise ValueError("실제 이미지 내용과 관련된 태그 1~12개가 필요합니다.")
    if not isinstance(rights, str) or not 1 <= len(rights.strip()) <= 300:
        raise ValueError("확인된 사용 권한을 기록하세요.")
    data = asset.read_bytes()
    if hashlib.sha256(data).hexdigest() != ident:
        raise ValueError("이미지가 바뀌었습니다. 다시 가져와 주세요.")
    target = Path(folder) / "studio-assets" / f"{ident}.png"
    meta = {"source":"ai_generated", "asset_id":ident, "rights":rights.strip(),
            "tags":sorted({t.strip().lower() for t in tags}), "defects":[]}
    descriptor = target.with_suffix(".json")
    info = json.dumps(meta, ensure_ascii=False, sort_keys=True).encode()
    if descriptor.exists() and descriptor.read_bytes() != info:
        raise ValueError("이 카드에 이미 등록된 이미지의 권한·태그는 덮어쓰지 않습니다.")
    return f"studio-assets/{ident}.png", ((target, data),(descriptor, info))


def write_bytes(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as f:
        tmp = f.name
        try:
            f.write(data)
            f.close()
            os.replace(tmp, path)
        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)


CARD_TYPES = {"compare", "calc", "steps", "check"}
MAX_ROWS = 60


def _index(value, rows, allow_end=False):
    limit = len(rows) if allow_end else len(rows) - 1
    if type(value) is not int or not 0 <= value <= limit:
        raise ValueError("존재하는 장면/페이지 번호를 지정하세요. 첫 인덱스는 0입니다.")
    return value


def _new_row(kind, item):
    if not isinstance(item, dict):
        raise ValueError("추가할 장면/페이지는 객체여야 합니다.")
    if kind == "reel":
        if not set(item) <= {"caption", "dur", "transition"}:
            raise ValueError("새 장면은 caption·dur·transition만 지정할 수 있습니다. 이미지·음성은 별도 도구로 넣으세요.")
        caption = item.get("caption")
        if not isinstance(caption, str) or not caption.strip() or len(caption) > 600:
            raise ValueError("새 장면 자막은 1~600자로 입력하세요.")
        dur = item.get("dur", 3)
        if type(dur) not in (float, int) or not 1.2 <= dur <= 60 or not math.isfinite(dur):
            raise ValueError("길이는 1.2~60초입니다.")
        row = {"type": "studio-note", "dur": dur, "caption": caption}
        if "transition" in item:
            if item["transition"] not in TRANSITIONS:
                raise ValueError("지원하지 않는 전환입니다.")
            row["transition"] = item["transition"]
        return row
    if not set(item) <= {"headline", "body", "type"}:
        raise ValueError("새 페이지는 headline·body·type만 지정할 수 있습니다. 이미지는 별도 도구로 넣으세요.")
    headline = item.get("headline")
    if not isinstance(headline, str) or not headline.strip() or len(headline) > 600:
        raise ValueError("새 페이지 제목은 1~600자로 입력하세요.")
    body = item.get("body", "")
    if not isinstance(body, str) or len(body) > 600:
        raise ValueError("새 페이지 본문은 600자 이하여야 합니다.")
    row_type = item.get("type", "check")
    if row_type not in CARD_TYPES:
        raise ValueError("새 페이지 유형은 compare·calc·steps·check 중 하나여야 합니다.")
    # A new card is an editable draft in the renderer's schema, not a memo:
    # fill every required field, but only with explicit "확인 필요"
    # placeholders. No numbers, verdicts or evidence are invented; the
    # image/source gates keep it unrenderable until a human/agent supplies
    # a real subject image and checked sources.
    title = headline.splitlines()
    lines = [line.strip() for line in body.splitlines() if line.strip()][:6]
    row = {"type": row_type, "headline": title, "title": title, "body": body,
           "image": "", "claim_keywords": [],
           "evidence_source": "출처 확인 필요", "checked_at": "",
           "asset_kind": "캡처슬롯"}
    if row_type in ("steps", "check"):
        items = [{"title": line, "sub": ""} for line in lines]
        while len(items) < 2:
            items.append({"title": "확인 필요", "sub": "조건·근거 입력 필요"})
        if row_type == "check":
            for it in items:
                it["mark"] = "warn" if it["title"] == "확인 필요" else "check"
        row["items"] = items
        row["note"] = "" if lines else "항목 입력 필요"
    elif row_type == "compare":
        row["left"] = {"label": "A안", "value": "확인 필요",
                       "rows": lines[:3] or ["기준 확인 필요"]}
        row["right"] = {"label": "B안", "value": "확인 필요",
                        "rows": ["기준 확인 필요"]}
        row["verdict"] = "비교 기준 확인 필요"
    else:  # calc: bar value is a scale placeholder, never a claimed figure
        row["formula"] = "숫자 입력 필요"
        row["result"] = "확인 필요"
        row["bars"] = [{"label": "기준", "value": 1, "display": "확인 필요"}]
        row["note"] = "확인 전 수치 아님 — 조건과 함께 입력 필요"
    return row


def structural_edit(edit, kind, rows):
    """Apply add/delete/move/duplicate. Return False for field edits."""
    op = edit.get("op")
    if op is None:
        return False
    if op == "add":
        if not set(edit) <= {"op", "index", "item"}:
            raise ValueError("지원하지 않는 추가 필드입니다.")
        if len(rows) >= MAX_ROWS:
            raise ValueError(f"장면/페이지는 최대 {MAX_ROWS}개입니다.")
        index = _index(edit["index"], rows, allow_end=True) if "index" in edit else len(rows)
        rows.insert(index, _new_row(kind, edit.get("item")))
    elif op == "delete":
        if set(edit) != {"op", "index"}:
            raise ValueError("삭제는 index만 지정하세요.")
        if len(rows) <= 1:
            raise ValueError("마지막 장면/페이지는 삭제할 수 없습니다.")
        rows.pop(_index(edit.get("index"), rows))
    elif op == "move":
        if set(edit) != {"op", "from", "to"}:
            raise ValueError("이동은 from·to만 지정하세요.")
        src = _index(edit.get("from"), rows)
        dst = _index(edit.get("to"), rows)
        rows.insert(dst, rows.pop(src))
    elif op == "duplicate":
        if set(edit) != {"op", "index"}:
            raise ValueError("복제는 index만 지정하세요.")
        if len(rows) >= MAX_ROWS:
            raise ValueError(f"장면/페이지는 최대 {MAX_ROWS}개입니다.")
        index = _index(edit.get("index"), rows)
        row = copy.deepcopy(rows[index])
        # A copy must not inherit proof of work done on the original:
        # voice/word alignment and visual inspection belong to that row only.
        for key in ("voice", "words", "visual_inspection", "checked_at",
                    "defect_check", "defect_inspection"):
            row.pop(key, None)
        rows.insert(index + 1, row)
    else:
        raise ValueError("지원하지 않는 편집 연산입니다. add·delete·move·duplicate 중 하나여야 합니다.")
    return True


def apply_edits(doc, kind, edits, reels, project_folder):
    writes = {}
    rows = doc.get("scenes" if kind == "reel" else "slides")
    if not isinstance(rows, list) or not isinstance(edits, list) or not 1 <= len(edits) <= 30:
        raise ValueError("편집은 한 번에 1~30개를 지정하세요.")
    fields = ({"caption", "dur", "transition", "asset_id", "asset_kind", "asset_rights"}
              if kind == "reel" else {"headline", "body", "asset_id", "asset_kind", "asset_rights", "asset_tags"})
    for edit in edits:
        if isinstance(edit, dict) and structural_edit(edit, kind, rows):
            continue
        if not isinstance(edit, dict) or not set(edit) <= (fields | {"index"}) or len(edit) < 2:
            raise ValueError("지원하지 않는 편집 필드입니다.")
        i = edit.get("index")
        if type(i) is not int or not 0 <= i < len(rows) or not isinstance(rows[i], dict):
            raise ValueError("존재하는 장면/페이지 번호를 지정하세요. 첫 인덱스는 0입니다.")
        row = rows[i]
        for key in {"headline", "body", "caption"} & edit.keys():
            val = edit[key]
            if not isinstance(val, str) or len(val) > 600 or not val.strip():
                raise ValueError("편집 문구는 1~600자로 입력하세요.")
            row[key] = val.splitlines() if key == "headline" else val
            if key == "headline" and kind == "card" and row.get("type") in CARD_TYPES:
                row["title"] = row[key]
            if kind == "card":
                row.pop("visual_inspection", None)
                row.pop("checked_at", None)
            if key == "caption":
                row.pop("words", None)
                if row.get("voice"):
                    raise ValueError("음성이 있는 장면은 음성·자막을 함께 재생성한 뒤 수정하세요.")
        if "dur" in edit:
            dur = edit["dur"]
            if type(dur) not in (float, int) or not 1.2 <= dur <= 60 or not math.isfinite(dur):
                raise ValueError("길이는 1.2~60초입니다.")
            if row.get("voice"):
                raise ValueError("음성이 있는 장면의 길이는 이 도구에서 바꾸지 않습니다.")
            row["dur"] = dur
        if "transition" in edit:
            if not isinstance(edit["transition"], str) or edit["transition"] not in TRANSITIONS:
                raise ValueError("지원하지 않는 전환입니다.")
            row["transition"] = edit["transition"]
        if edit.keys() & {"asset_id", "asset_kind", "asset_rights", "asset_tags"}:
            if kind == "card":
                if row.get("evidence_slot") or row.get("evidence_claim") == "실증" or row.get("capture_panel"):
                    raise ValueError("실제 캡처·실증 슬롯을 AI 이미지로 바꿀 수 없습니다.")
                rel, files = card_asset(edit, reels, project_folder)
                for target, content in files:
                    if target in writes and content != writes[target]:
                        raise ValueError("같은 이미지에 다른 권한·태그를 적용할 수 없습니다.")
                    writes[target] = content
                row.update(image=rel, ai_label=True, ai_label_text="AI 생성 이미지")
                for key in ("visual_inspection", "defect_check", "defect_inspection", "asset_kind"):
                    row.pop(key, None)
                caption = doc.get("caption") or ""
                if not isinstance(caption, str):
                    raise ValueError("카드 캡션은 문자열이어야 합니다.")
                if "AI 생성" not in caption:
                    doc["caption"] = (caption + "\n\n일부 이미지는 AI 생성 이미지입니다.").strip()
                continue
            ident = edit.get("asset_id")
            asset = asset_path(reels, ident)
            kind_value = edit.get("asset_kind")
            rights = edit.get("asset_rights", "")
            if i == 0 or row.get("type") in ("hook", "cta", "warning", "counter"):
                raise ValueError("훅·CTA·경고·수치 장면은 이미지 장면으로 덮어쓸 수 없습니다.")
            if kind_value not in ("generated", "capture", "official", "stock") or not asset.is_file():
                raise ValueError("가져온 이미지와 출처 유형을 지정하세요.")
            if not isinstance(rights, str) or len(rights) > 300:
                raise ValueError("사용 권한 기록은 300자 이하여야 합니다.")
            row["type"] = "media"
            row["media"] = {"src": f"studio-assets/{ident}.png", "kind": kind_value,
                            "rights": rights.strip()}
    for target, data in writes.items():
        write_bytes(target, data)
    return doc
