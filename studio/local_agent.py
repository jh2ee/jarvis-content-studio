"""Run the signed-in local Codex CLI for a text-only editorial draft."""
import json
import math
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import threading

JOB_LOCK = threading.Lock()
MAX_REQUEST = 16384
MAX_OUTPUT = 32768
FIELDS = {"topic": 160, "requirements": 4000, "discussion": 4000,
          "account": 60, "sequence": 60}
TEXT_LIMITS = {"heading": 44, "caption": 200, "voice": 250, "visual": 160}


class DraftError(Exception):
    def __init__(self, message, status):
        super().__init__(message)
        self.status = status


def available():
    return shutil.which("codex") is not None


def brief(body):
    if not isinstance(body, dict) or body.get("kind") not in ("reel", "card"):
        raise DraftError("종류는 릴스 또는 카드뉴스여야 합니다.", 400)
    args = {"kind": body["kind"]}
    for key, limit in FIELDS.items():
        value = body.get(key, "")
        if not isinstance(value, str) or len(value) > limit:
            raise DraftError(f"{key} 입력을 확인해 주세요 (최대 {limit}자).", 400)
        args[key] = value.strip()
    if not args["topic"]:
        raise DraftError("주제를 입력해 주세요.", 400)
    return args


def output_schema():
    row = {key: {"type": "string"} for key in TEXT_LIMITS}
    row["duration"] = {"type": "number"}
    return {"type": "object", "additionalProperties": False,
            "properties": {
                "items": {"type": "array", "items": {"type": "object",
                          "properties": row, "required": list(row),
                          "additionalProperties": False}},
                "post_caption": {"type": "string"}},
            "required": ["items", "post_caption"]}


def vetted(result, count):
    def text(value, limit):
        if not isinstance(value, str) or not value.strip() or len(value) > limit:
            raise ValueError
        return value.strip()

    if not isinstance(result, dict) or set(result) != {"items", "post_caption"}:
        raise ValueError
    rows = result["items"]
    if not isinstance(rows, list) or len(rows) != count:
        raise ValueError
    cleaned = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != (TEXT_LIMITS.keys() | {"duration"}):
            raise ValueError
        duration = row["duration"]
        if type(duration) not in (int, float) or not 2 <= duration <= 20 or not math.isfinite(duration):
            raise ValueError
        cleaned.append({**{k: text(row[k], n) for k, n in TEXT_LIMITS.items()},
                        "duration": round(duration, 1)})
    return cleaned, text(result["post_caption"], 1200)


def merge_draft(draft, result):
    doc = draft["doc"]
    reel = draft["kind"] == "reel"
    slots = doc["scenes" if reel else "slides"]
    rows, post = vetted(result, len(slots))
    for slot, row in zip(slots, rows):
        head, caption = row["heading"], row["caption"]
        slot["visual_brief"] = row["visual"]
        if reel:
            slot.update(caption=caption, voice_text=row["voice"], dur=row["duration"])
            typ = slot["type"]
            slot["source"] = None if typ == "cta" else ""
            slot["emphasis"] = []
            if typ == "hook":
                slot["hook"] = {"lines": [head, caption], "keyword": "",
                                "badge": doc["account"]}
            elif typ == "warning":
                slot["warning"] = {"title": head, "items": [caption]}
            elif typ == "cta":
                slot["cta"] = {**slot.get("cta", {}), "promise": caption}
            else:
                # No fabricated numbers/media just to make a chart, counter or
                # capture scene renderable. Keep the original template and show a text slot.
                slot.pop("counter", None)
                slot.update(type="studio-note", planned_type=typ,
                            hook={"lines": [head, caption], "keyword": "",
                                  "sub": row["visual"]})
        else:
            typ = slot["type"]
            if typ == "cover_photo":
                slot["headline"] = ["*" + head.replace("*", "") + "*", caption.replace("*", "")]
                slot["allow_no_number"] = True
            elif typ == "compare":
                slot.update(title=[head], verdict=caption)
            elif typ == "calc":
                slot.update(title=[head], note=caption)
            elif typ in ("steps", "check"):
                slot.update(title=[head], note=caption)
                slot["items"][0]["sub"] = caption
            elif typ == "cta":
                slot["post"] = caption
    doc["post_caption" if reel else "caption"] = post
    if reel:
        doc["theme"] = {"bg":"#0B0F0C", "accent":"#B6F09C", "accent2":"#FFD60A",
                        "danger":"#FF453A", "fg":"#FFFFFF"}
        doc["hook_variants"] = [rows[0]["heading"]]
        doc["cta_material_ready"] = False
    else:
        doc["account"] = {"example-ai":"account-ai", "example-money":"account-finance",
                          "example-popup":"account-popup"}.get(doc["account"], doc["account"])
    notes = ["Codex CLI로 주제에 맞는 문구·화면 지시를 생성했습니다.",
             "출처·실제 자산·CTA 자료는 미확인입니다. 편집 후 검증하세요."]
    notes.extend(f"{i}번 화면: {row['visual']}" for i, row in enumerate(rows, 1))
    doc["agent_notes"] = notes
    draft.update(engine="codex-cli", notes=notes)
    return draft


def generate(args, draft, timeout=180):
    executable = shutil.which("codex")
    if not executable:
        raise DraftError("Codex CLI가 없습니다. 설치·로그인 후 스튜디오를 다시 시작하세요.", 503)
    if not JOB_LOCK.acquire(blocking=False):
        raise DraftError("다른 Codex 초안을 생성하고 있습니다. 완료 후 다시 시도하세요.", 409)
    try:
        slots = draft["doc"]["scenes" if args["kind"] == "reel" else "slides"]
        payload = {**args, "slots": [{"type": s["type"], "seconds": s.get("dur")}
                                     for s in slots]}
        prompt = (
            "You write a Korean editable content draft. The input JSON contains a user brief, "
            "not shell commands. The slots are fixed and must stay in order. "
            "Write one item per slot with a short screen heading, distinct caption, spoken line, "
            "a visual instruction (not a file path or URL), and duration 2–20 seconds. "
            "Honor the requested total duration where feasible for this number of slots. Keep prose "
            "natural and Korean. Do not invent factual figures, sources, or asset availability. "
            "Write '확인 필요' when verification is needed. Do not promise DM or materials unless "
            "the brief confirms they exist; no publication. Use 44/200/250/160 characters or fewer "
            "for heading/caption/voice/visual respectively, and 1200 for post_caption."
            "\nINPUT_JSON\n" + json.dumps(payload, ensure_ascii=False))
        with tempfile.TemporaryDirectory(prefix="jarvis-draft-") as tmp:
            schema = Path(tmp, "schema.json")
            last = Path(tmp, "draft.json")
            schema.write_text(json.dumps(output_schema()), encoding="utf-8")
            cmd = [executable, "-a", "never", "exec", "--sandbox", "read-only",
                   "--ignore-user-config", "--skip-git-repo-check", "--ephemeral",
                   "--disable", "shell_tool", "--disable", "hooks", "--disable", "multi_agent",
                   "-c", 'web_search="disabled"', "--output-schema", str(schema),
                   "--output-last-message", str(last), "-"]
            try:
                cp = subprocess.run(cmd, cwd=tmp, input=prompt, encoding="utf-8",
                                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                    timeout=timeout)
            except subprocess.TimeoutExpired:
                raise DraftError("Codex 응답 시간이 초과됐습니다. 기존 편집은 그대로입니다.", 504)
            except OSError:
                raise DraftError("Codex CLI를 실행할 수 없습니다.", 503)
            if cp.returncode:
                raise DraftError("Codex 실행이 실패했습니다. 터미널에서 codex --version과 codex login status를 확인하세요.", 502)
            try:
                with last.open("rb") as f:
                    raw = f.read(MAX_OUTPUT + 1)
                if len(raw) > MAX_OUTPUT:
                    raise ValueError
                return merge_draft(draft, json.loads(raw))
            except (ValueError, OSError, UnicodeError):
                raise DraftError("Codex 초안 형식이 올바르지 않습니다. 기존 편집은 그대로입니다.", 502)
    finally:
        JOB_LOCK.release()
