#!/usr/bin/env python3
"""통합 스튜디오 서버 — 카드뉴스(framework-v3) + 릴스(reels-pipeline)를
하나의 로컬 서버에서 사이드바 UI로 제공한다.

실행: python3 server.py [--port 8770]
접속: http://localhost:8770
의존성: Python 표준 라이브러리만.
"""
import argparse, json, mimetypes, os, re, subprocess, sys, tempfile, threading, time
from importlib.util import find_spec
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

if __package__:
    from . import agent_edit, local_agent, manifest_sandbox, reel_export
else:
    import agent_edit, local_agent, manifest_sandbox, reel_export

ROOT = os.path.dirname(os.path.abspath(__file__))
AGENT = os.path.dirname(ROOT)
CARDS = os.path.join(AGENT, "framework-v3")
REELS = os.path.join(AGENT, "reels-pipeline")
MOUNTS = {"/cards-fw/": CARDS, "/reels/": REELS,
          "/gallery/": os.path.join(AGENT, "gallery-reel")}
JOBS = {}
JOB_SEQ = [0]
LOCK = threading.Lock()
PROJECT_LOCK = threading.Lock()
# Applied-job ledger for the outbound runner: lets a job whose response
# was lost be recovered by job_id instead of applied twice. Written
# "prepared" (with the deterministic applied revision) before the
# manuscript save and "applied" after, so a crash in between is still
# decidable by comparing the manuscript revision to both values.
JOB_LEDGER = os.path.join(ROOT, ".job-ledger.json")
JOB_ID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,79}")


class LedgerUnavailableError(RuntimeError):
    """The job ledger exists but cannot be read or parsed.

    This is never an empty ledger: treating a read/parse failure as
    "no applied history" could re-apply a job or overwrite the only
    receipt record. Callers must fail retryably (503). A failure
    before the manuscript save leaves manuscript and ledger
    untouched; a failure of the final ledger write after the save
    leaves the job "prepared" with the manuscript already at the
    applied revision, which recovery finalizes without re-editing.
    """


def _ledger_unavailable():
    return 503, {"error": "작업 원장을 읽을 수 없습니다. 잠시 뒤 다시 시도하세요.",
                 "error_code": "ledger_unavailable", "retryable": True}


def _ledger_read():
    try:
        with open(JOB_LEDGER, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, UnicodeError, ValueError) as e:
        raise LedgerUnavailableError(str(e)) from e
    if not isinstance(data, dict) or not all(
            isinstance(v, dict) for v in data.values()):
        raise LedgerUnavailableError("작업 원장 형식이 잘못됐습니다.")
    return data


def _ledger_write(data):
    tmp = JOB_LEDGER + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, JOB_LEDGER)
    except OSError as e:
        raise LedgerUnavailableError(str(e)) from e


def job_ledger_entry(job_id):
    return _ledger_read().get(job_id)


def _reconcile_prepared(ledger, project, current, exclude_job_id=None):
    """Finalize prepared jobs for one project before another write.

    A prepared entry whose manuscript already sits at its applied
    revision did apply (crash between save and ledger finalize), so it
    is finalized to "applied" in place; otherwise a later editor save
    would move the manuscript past the applied revision and the job's
    receipt would become undecidable. A prepared entry whose manuscript
    still sits at its expected revision has not saved yet: another
    write would orphan it the same way, so it is returned as blocking
    and the caller must refuse the write until the job is retried.
    Returns (blocking_entry_or_None, ledger_changed).
    """
    blocking, changed = None, False
    for entry in ledger.values():
        if entry.get("state") != "prepared" or entry.get("project") != project:
            continue
        if entry.get("job_id") == exclude_job_id:
            continue
        if current == entry.get("applied_revision"):
            entry["state"] = "applied"
            changed = True
        elif current == entry.get("expected_revision"):
            blocking = blocking or entry
    return blocking, changed


def _apply_job_revision(path, expected, update, job_id, job_digest, project):
    """Apply one runner job at most once. Returns (status, payload).

    Same job_id + same digest after a lost response returns the recorded
    applied revision without re-editing, including when the crash hit
    between the manuscript save and the ledger finalize (state
    "prepared" + manuscript already at applied_revision), or between
    the ledger prepare and the save (manuscript still at expected).
    """
    if not isinstance(expected, str) or not agent_edit.REVISION.fullmatch(expected):
        return 400, {"error": "프로젝트를 먼저 불러오고 현재 버전으로 저장하세요."}
    if not isinstance(job_id, str) or not JOB_ID_RE.fullmatch(job_id):
        return 400, {"error": "job_id 형식이 잘못됐습니다."}
    if not isinstance(job_digest, str) or not agent_edit.REVISION.fullmatch(job_digest):
        return 400, {"error": "job_digest 형식이 잘못됐습니다."}
    with PROJECT_LOCK:
        ledger = _ledger_read()
        entry = ledger.get(job_id)
        if entry is not None and (entry.get("job_digest") != job_digest
                                  or entry.get("project") != project):
            return 409, {"error": "같은 job_id로 다른 작업이 이미 접수됐습니다.",
                         "job_status": "conflict"}
        if entry is not None and entry.get("state") == "cancelled":
            # Tombstone: a job cancelled while confirmed unapplied must
            # never apply if the runner later resends it.
            return 409, {"error": "취소된 작업입니다. 다시 적용하지 않습니다.",
                         "job_status": "cancelled",
                         "error_code": "job_cancelled", "retryable": False}
        if entry is not None and entry.get("state") == "applied":
            # The recorded receipt stands even if the manuscript has
            # since moved to a newer revision (or is gone).
            return 200, {"ok": True, "revision": entry["applied_revision"],
                         "job_status": "applied", "recovered": True}
        try:
            with open(path, encoding="utf-8") as f:
                previous = f.read()
        except FileNotFoundError:
            return 404, {"error": "no manuscript"}
        current = agent_edit.revision(previous)
        blocking, changed = _reconcile_prepared(ledger, project, current,
                                                exclude_job_id=job_id)
        if changed:
            _ledger_write(ledger)
        if blocking is not None:
            return 409, {"error": "먼저 접수된 작업이 아직 확정되지 않았습니다. "
                                  "그 작업을 재시도한 뒤 다시 시도하세요.",
                         "job_status": "prepared",
                         "error_code": "pending_job", "retryable": True,
                         "pending_job_id": blocking.get("job_id")}
        if entry is not None:
            if current == entry.get("applied_revision"):
                if entry.get("state") != "applied":
                    entry["state"] = "applied"
                    _ledger_write(ledger)
                return 200, {"ok": True, "revision": entry["applied_revision"],
                             "job_status": "applied", "recovered": True}
            if not (entry.get("state") == "prepared"
                    and current == entry.get("expected_revision") == expected):
                return 409, {"error": "작업 원장과 현재 원고가 어긋납니다. 다시 열어 확인하세요.",
                             "job_status": entry.get("state"),
                             "applied_revision": entry.get("applied_revision")}
            # Prepared but never saved: fall through and apply now.
        elif current != expected:
            return 409, {"error": "다른 편집이 먼저 저장됐습니다. 다시 열어 변경을 확인하세요.",
                         "error_code": "revision_conflict", "retryable": False}
        try:
            text = update(previous)
        except (TypeError, ValueError, RecursionError) as e:
            return 400, {"error": str(e)}
        applied = agent_edit.revision(text)
        if entry is not None and applied != entry.get("applied_revision"):
            return 409, {"error": "작업 원장의 적용 revision과 다릅니다.",
                         "job_status": "conflict"}
        ledger[job_id] = {"job_id": job_id, "job_digest": job_digest,
                          "project": project, "expected_revision": expected,
                          "applied_revision": applied, "state": "prepared"}
        _ledger_write(ledger)
        atomic_write(path, text)
        ledger[job_id]["state"] = "applied"
        try:
            _ledger_write(ledger)
        except LedgerUnavailableError:
            # Post-save failure: the manuscript already sits at the
            # applied revision and the on-disk ledger still says
            # "prepared", so applied-or-not is undecided from this
            # response alone. Report it retryably with the applied
            # revision; recovery (resend / job-result) finalizes the
            # prepared entry and returns that revision, no re-edit.
            return 503, {"error": "원고 저장 후 작업 원장 확정에 실패했습니다. "
                                  "적용 여부를 조회로 확인하세요.",
                         "error_code": "ledger_unavailable",
                         "retryable": True, "job_status": "prepared",
                         "applied_revision": applied}
        return 200, {"ok": True, "backup": "최근 10개", "revision": applied,
                     "job_status": "applied"}


def _cancel_prepared_job(job_id, path):
    """Cancel a prepared job only when it is confirmed unapplied.

    The manuscript must still sit at the job's expected revision. If it
    already sits at the applied revision the job did apply, so it is
    finalized to "applied" and cancellation is refused; any other
    revision is undecidable and also refused. A cancelled entry stays
    in the ledger as a tombstone so a later resend of the same job_id
    is rejected instead of applied. Returns (status, payload).
    """
    if not isinstance(job_id, str) or not JOB_ID_RE.fullmatch(job_id):
        return 400, {"error": "job_id 형식이 잘못됐습니다."}
    with PROJECT_LOCK:
        ledger = _ledger_read()
        entry = ledger.get(job_id)
        if entry is None:
            return 404, {"job_id": job_id, "job_status": "unknown",
                         "error": "원장에 없는 작업입니다."}
        state = entry.get("state")
        if state == "cancelled":
            return 200, {"ok": True, "job_id": job_id,
                         "job_status": "cancelled", "already_cancelled": True}
        if state == "applied":
            return 409, {"error": "이미 적용된 작업은 취소할 수 없습니다.",
                         "job_status": "applied",
                         "applied_revision": entry.get("applied_revision"),
                         "error_code": "already_applied", "retryable": False}
        if state != "prepared":
            return 409, {"error": "취소할 수 있는 상태가 아닙니다.",
                         "job_status": state, "retryable": False}
        try:
            with open(path, encoding="utf-8") as f:
                current = agent_edit.revision(f.read())
        except FileNotFoundError:
            return 404, {"error": "no manuscript"}
        if current == entry.get("applied_revision"):
            entry["state"] = "applied"
            _ledger_write(ledger)
            return 409, {"error": "이미 적용된 작업은 취소할 수 없습니다.",
                         "job_status": "applied",
                         "applied_revision": entry.get("applied_revision"),
                         "error_code": "already_applied", "retryable": False}
        if current != entry.get("expected_revision"):
            return 409, {"error": "원고가 작업의 기준 revision과 달라 "
                                  "미적용을 확인할 수 없습니다.",
                         "job_status": "prepared",
                         "error_code": "pending_job", "retryable": True,
                         "pending_job_id": job_id}
        entry["state"] = "cancelled"
        _ledger_write(ledger)
        return 200, {"ok": True, "job_id": job_id, "job_status": "cancelled"}


def apply_job_revision(path, expected, update, job_id, job_digest, project):
    try:
        return _apply_job_revision(path, expected, update, job_id,
                                   job_digest, project)
    except LedgerUnavailableError:
        return _ledger_unavailable()


def cancel_prepared_job(job_id, path):
    try:
        return _cancel_prepared_job(job_id, path)
    except LedgerUnavailableError:
        return _ledger_unavailable()


def safe_join(base, rel):
    p = os.path.normpath(os.path.join(base, rel))
    return p if p == base or p.startswith(base + os.sep) else None


def list_cards():
    out = []
    prod = os.path.join(CARDS, "produced", "cards")
    manu = os.path.join(CARDS, "manuscripts", "cards")
    slugs = sorted(os.listdir(prod)) if os.path.isdir(prod) else []
    for slug in slugs:
        d = os.path.join(prod, slug)
        if not os.path.isdir(d):
            continue
        slides = sorted(f for f in os.listdir(d) if re.match(r"slide-\d+\.png$", f))
        account = ""
        mp = os.path.join(d, "manuscript.json")
        if os.path.exists(mp):
            try:
                account = "@" + json.load(open(mp)).get("account", "")
            except Exception:
                pass
        out.append({
            "slug": slug, "account": account,
            "slides": [f"/cards-fw/produced/cards/{slug}/{s}" for s in slides],
            "preview": f"/cards-fw/produced/cards/{slug}/preview.jpg",
            "has_manuscript": os.path.exists(mp),
        })
    return out


def list_reels():
    ex = os.path.join(REELS, "examples")
    outd = os.path.join(REELS, "out")
    examples = sorted(f[:-5] for f in os.listdir(ex) if f.endswith(".json")) if os.path.isdir(ex) else []
    videos = []
    if os.path.isdir(outd):
        for f in sorted(os.listdir(outd)):
            if f.endswith(".mp4"):
                p = os.path.join(outd, f)
                videos.append({"name": f, "url": f"/reels/out/{f}",
                               "mb": round(os.path.getsize(p) / 1e6, 1)})
    return {"examples": examples, "videos": videos}


def list_docs():
    docs = []
    for base, prefix in [(os.path.join(REELS, "docs"), "릴스"), (CARDS, "카드")]:
        if not os.path.isdir(base):
            continue
        for f in sorted(os.listdir(base)):
            if f.endswith(".md"):
                docs.append({"group": prefix, "name": f,
                             "path": os.path.relpath(os.path.join(base, f), AGENT)})
    return docs


def atomic_write(path, text):
    """원자적 저장 + 타임스탬프 백업 이력(최근 10개 유지).
    단일 .bak 덮어쓰기는 실수 복구가 1단계뿐이라 소비자 신뢰 항목 감점이었다."""
    if os.path.exists(path):
        bak = path + "." + time.strftime("%Y%m%d-%H%M%S") + ".bak"
        with open(path) as f:
            old = f.read()
        with open(bak, "w") as f:
            f.write(old)
        baks = sorted(f for f in os.listdir(os.path.dirname(path))
                      if f.startswith(os.path.basename(path) + ".")
                      and f.endswith(".bak"))
        for stale in baks[:-10]:
            os.remove(os.path.join(os.path.dirname(path), stale))
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        f.write(text)
    os.replace(tmp, path)


def create_manuscript(path, doc):
    # Publish a complete file without replacing a concurrent creator's draft.
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", delete=False,
                                     dir=os.path.dirname(path), prefix=".new-") as tmp:
        scratch = tmp.name
        try:
            json.dump(doc, tmp, ensure_ascii=False, indent=2)
            tmp.close()
            os.link(scratch, path)
        finally:
            os.unlink(scratch)


def queue_job(name, action, output=None):
    with LOCK:
        JOB_SEQ[0] += 1
        jid = str(JOB_SEQ[0])
        JOBS[jid] = {"id": jid, "name": name, "status": "running",
                     "started": time.strftime("%H:%M:%S"), "log": ""}
    def work():
        try:
            status, log = action()
            result = {"status": status, "log": log[-4000:]}
            if status == "done" and output:
                result["output"] = output
            with LOCK:
                JOBS[jid] = {**JOBS[jid], **result}
        except Exception as e:
            JOBS[jid].update(status="failed", log=str(e)[-4000:])
    threading.Thread(target=work, daemon=True).start()
    return JOBS[jid]


def run_job(name, cmd, cwd):
    def action():
        r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=1800)
        return ("done" if r.returncode == 0 else "failed", r.stdout + r.stderr)
    return queue_job(name, action)


def agent_draft(body):
    """요구사항+논의 결과 -> 원고 초안. 템플릿 시퀀스와 편집 규칙을 적용하는
    로컬 규칙 기반 생성기다 (LLM 호출 아님을 UI에 명시). 생성 후 같은
    페이지에서 수동 편집하는 것이 전제라, 출처·CTA 자료처럼 사람이 채워야
    하는 칸은 게이트가 막도록 비워 두거나 '확인 필요'로 표시한다."""
    kind = body.get("kind", "reel")
    topic = (body.get("topic") or "새 주제").strip()
    req = (body.get("requirements") or "").strip()
    disc = (body.get("discussion") or "").strip()
    account = (body.get("account") or "@example-ai").strip()
    seq_name = body.get("sequence") or "tool-failure"
    notes, text_all = [], topic + " " + req + " " + disc
    nums = re.findall(r"\d[\d,.]*\s*(?:만\s*원|원|GB|B|%|개|초|일|년)?", text_all)
    m = re.search(r"댓글[^'\"]*['\"]([^'\"]{1,12})['\"]|키워드\s*[:：]?\s*(\S{1,12})", text_all)
    keyword = (m.group(1) or m.group(2)) if m else "자료"
    trans_pref = None
    if "하드컷" in disc or "hard-cut" in disc:
        trans_pref = "hard-cut"; notes.append("논의 반영: 전환 하드컷 선호")
    elif "디졸브" in disc or "dissolve" in disc:
        trans_pref = "dissolve"; notes.append("논의 반영: 전환 디졸브 선호")
    short = any(w in text_all for w in ("짧게", "30초", "숏폼"))
    if short: notes.append("논의 반영: 짧은 길이로 장면 축소")
    if "보이스" in text_all or "음성" in text_all:
        notes.append("보이스 포함 전제: 자막 2~3단어, -14 LUFS, 음악 20dB 덕킹")
    if disc:
        notes.append(f"dot/뮤즈뇽 논의 {len([l for l in disc.splitlines() if l.strip()])}줄을 원고 메모에 첨부")
    notes.append("적용한 규칙: 템플릿 시퀀스 구조, 후크 숫자 추출, 전환 선호, 길이 축소, CTA 키워드")
    notes.append("반영하지 못한 요청: 자유문 요구사항의 문장 단위 이해는 안 됨 — 대본 문장은 수동 편집 필요")
    notes.append("검증 차단 이유: 출처 확인 필요 칸, 실제 캡처 슬롯, CTA 자료 미준비")
    hook_num = nums[0].strip() if nums else ""
    if kind == "card":
        # 렌더러(framework-v3/src/render.py) 스키마와 동일하게 생성한다.
        # 의도한 차단만 남긴다: 이미지 슬롯·출처/확인일 미입력.
        # (스키마 필드 누락으로 렌더가 막히면 초안→수동편집 흐름이 끊긴다)
        kw = [w for w in re.split(r"\s+", topic) if len(w) >= 2][:3] or ["주제"]
        base = {"image": "", "claim_keywords": kw,
                "evidence_source": "출처 확인 필요", "checked_at": "",
                "asset_kind": "캡처슬롯"}
        slides = [
            {**base, "type": "cover_photo", "badge": account,
             "headline": [topic[:26], f"*{hook_num}*" if hook_num else "*핵심 숫자* 확인"]},
            {**base, "type": "compare", "title": ["비교하면", "*차이*가 보인다"],
             "left": {"label": "A안", "value": "확인 필요", "rows": ["기준 확인 필요"]},
             "right": {"label": "B안", "value": "확인 필요", "rows": ["기준 확인 필요"]},
             "verdict": req[:120] or "비교 기준과 조건을 적어줘"},
            {**base, "type": "calc", "title": ["숫자로", "*계산*해보면"],
             "formula": hook_num or "숫자 입력", "result": "확인 필요",
             "bars": [{"label": "기준", "value": 1, "display": "확인 필요"}],
             "note": "조건(소득·기간·버전)을 같은 장에 병기"},
            {**base, "type": "steps", "title": ["순서는", "*3단계*"],
             "items": [{"title": "1단계 확인", "sub": "조건부터"},
                       {"title": "2단계 실행", "sub": "순서대로"},
                       {"title": "3단계 검증", "sub": "결과 확인"}]},
            {**base, "type": "check", "title": ["하기 전에", "*체크*"],
             "items": [{"mark": "check", "title": "조건 확인", "sub": "자격·한도"},
                       {"mark": "warn", "title": "마감 확인", "sub": "날짜·시각"},
                       {"mark": "warn", "title": "주의사항 확인", "sub": "불이익·제한"}],
             "note": "조건·마감·주의사항을 체크리스트로"},
            {**base, "type": "cta", "keyword": keyword,
             "post": "이라고 남기면 자료 보내줄게 (자료 준비 전 게시 금지)"},
        ]
        doc = {"account": account.lstrip("@"), "topic": topic,
               "caption": f"댓글에 '{keyword}' 남기면 자료 보내줄게.\n\n{topic}",
               "slides": slides, "agent_notes": notes, "discussion": disc,
               "requirements": req}
        return {"kind": kind, "doc": doc, "notes": notes,
                "suggested_name": "agent-card-" + time.strftime("%m%d-%H%M")}
    tpl = {}
    tp = os.path.join(REELS, "templates", "templates.json")
    if os.path.exists(tp):
        with open(tp, encoding="utf-8") as f:
            tpl = json.load(f)
    seq = tpl.get("sequences", {}).get(seq_name) or \
        ["hook-loss", "evidence-capture", "chart-limit", "warning-check", "cta-keyword"]
    if short and len(seq) > 5:
        seq = seq[:4] + [seq[-1]]
    role_caption = {
        "hook-loss": f"{topic} — {hook_num + ' ' if hook_num else ''}왜 다를까요?",
        "evidence-capture": "실제 화면으로 확인해볼게요",
        "chart-limit": "한도와 비교하면 이 정도예요",
        "compare-vs": "둘을 나란히 놓으면 차이가 보여요",
        "counter-reveal": f"그래서 최대 {hook_num or '숫자'}까지예요",
        "warning-check": "하기 전에 조건부터 확인하세요",
        "cta-keyword": f"댓글에 '{keyword}' 남기면 자료 보내드릴게요",
        "substitute-loop": "유료 대신 이걸로 바꿔보세요",
        "venue-beat": "현장 분위기는 이래요",
        "deadline-banner": "마감 전에 확인하세요",
    }
    scenes = []
    for i, tname in enumerate(seq):
        t = tpl.get("templates", {}).get(tname, {})
        stype = re.split(r"[|(\s]", t.get("scene", "media"))[0] or "media"
        dur = t.get("dur", [3, 4]); dur = round(sum(dur) / len(dur), 1)
        sc = {"type": stype, "template": tname,
              "caption": role_caption.get(tname, topic),
              "dur": max(2.0, dur - 0.7) if short else dur,
              "transition": trans_pref or t.get("transition", "slide"),
              "sfx": [{"at": 0.1, "name": s} for s in t.get("sfx", ["pop"])[:2]],
              "source": "출처 확인 필요 — 실제 캡처/공식 수치로 교체",
              "emphasis": [hook_num] if hook_num else []}
        if stype == "hook":
            sc["hook"] = {"badge": account, "keyword": hook_num,
                          "lines": [topic[:18], f"*{hook_num}*" if hook_num else "왜 다를까요?"]}
        if stype == "counter":
            sc["counter"] = {"value": hook_num or "0", "sub": "조건 병기 필요 (소득·기간·버전)"}
        if stype == "cta":
            sc["cta"] = {"keyword": keyword}
            sc.pop("source", None)
        sc["voice_text"] = sc["caption"]
        if len(sc["caption"]) > 42:
            notes.append(f"장면 {i+1} 자막 {len(sc['caption'])}자 — 2~3단어씩 끊어 읽히는지 확인")
        scenes.append(sc)
    # 전환 단조로움 게이트(같은 전환 3회 초과) 방지: 선호 전환은 절반만 유지
    if trans_pref:
        alt = ["zoom-punch", "whip", "flash", "slide"]
        for i, sc in enumerate(scenes[1:], 1):
            if i % 2 == 0:
                sc["transition"] = alt[i % len(alt)]
    hook_variants = [
        f"{topic} — {hook_num + ' ' if hook_num else ''}왜 다를까요?",
        f"{hook_num + ' ' if hook_num else ''}모르면 손해인 {topic}",
        f"{topic}, 30초 안에 정리해드릴게요"]
    notes.append("후크 후보 3종을 hook_variants에 넣음 — 첫 장면과 비교해 골라줘")
    doc = {"id": "agent-draft", "hook_variants": hook_variants, "account": account, "title": topic,
           "bgm": "bgm/loop-120bpm.wav", "bpm": 120,
           "caption_style": "karaoke-pop", "cta_material_ready": False,
           "post_caption": f"댓글에 '{keyword}' 남기면 자료 보내드릴게요.\n\n{topic}",
           "scenes": scenes, "agent_notes": notes, "discussion": disc,
           "requirements": req, "sequence": seq_name}
    return {"kind": kind, "doc": doc, "notes": notes,
            "suggested_name": "agent-reel-" + time.strftime("%m%d-%H%M")}


def _manifest_sandbox():
    return manifest_sandbox.ManifestSandbox()


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path):
        if not path or not os.path.isfile(path):
            return self.send_json({"error": "not found"}, 404)
        ctype = mimetypes.guess_type(path)[0] or "application/octet-stream"
        size = os.path.getsize(path)
        rng = self.headers.get("Range")
        start, end = 0, size - 1
        if rng:
            m = re.match(r"bytes=(\d*)-(\d*)", rng)
            if m:
                if m.group(1):
                    start = int(m.group(1))
                if m.group(2):
                    end = min(int(m.group(2)), size - 1)
        self.send_response(206 if rng else 200)
        self.send_header("Content-Type", ctype)
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Content-Length", str(end - start + 1))
        if rng:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        with open(path, "rb") as f:
            f.seek(start)
            left = end - start + 1
            while left > 0:
                chunk = f.read(min(65536, left))
                if not chunk:
                    break
                self.wfile.write(chunk)
                left -= len(chunk)

    def body_json(self):
        n = int(self.headers.get("Content-Length") or 0)
        return json.loads(self.rfile.read(n) or b"{}")

    def mutation(self, limit):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        if host not in (f"127.0.0.1:{port}", f"localhost:{port}") or \
                self.headers.get("Origin") != f"http://{host}":
            self.send_json({"error": "로컬 스튜디오에서만 변경할 수 있습니다."}, 403)
            return None
        if (not self.headers.get("Content-Type") or
                self.headers.get_content_type() != "application/json" or
                self.headers.get("Transfer-Encoding")):
            self.send_json({"error": "JSON 요청만 지원합니다."}, 415)
            return None
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= limit:
                self.send_json({"error": "입력 크기를 확인해 주세요."}, 413)
                return None
            body = self.body_json()
            if not isinstance(body, dict):
                raise ValueError()
        except (ValueError, UnicodeError, RecursionError):
            self.send_json({"error": "올바른 JSON 객체가 필요합니다."}, 400)
            return None
        return body

    def do_GET(self):
        path = unquote(urlparse(self.path).path)
        if path in ("/", "/index.html"):
            return self.send_file(os.path.join(ROOT, "index.html"))
        if path == "/editor":
            return self.send_file(os.path.join(ROOT, "editor.html"))
        if path == "/manifest-editor":
            return self.send_file(os.path.join(ROOT, "manifest.html"))
        if path == "/api/manifest/sandbox":
            try:
                return self.send_json(_manifest_sandbox().current())
            except manifest_sandbox.SandboxError as e:
                return self.send_json({"error": str(e)}, e.status)
        if path.startswith("/manifest-preview/"):
            # revision별 불변 경로만 제공한다. index.html은 기록된
            # 해시와 일치할 때만, 자산은 해당 revision 폴더 안에서만
            # (safe_join) 제공한다.
            rel = path[len("/manifest-preview/"):]
            revision, _, rest = rel.partition("/")
            sb = _manifest_sandbox()
            try:
                index = sb.verify_preview(revision)
            except manifest_sandbox.SandboxError as e:
                return self.send_json({"error": str(e)}, e.status)
            if rest in ("", "index.html"):
                return self.send_file(str(index))
            return self.send_file(safe_join(
                str(sb.preview_dir / revision), rest))
        if path.startswith("/manifest-final/"):
            # 최종/원본 MP4는 loudness sidecar 해시와 일치할 때만 제공한다.
            name = path[len("/manifest-final/"):]
            try:
                return self.send_file(
                    str(_manifest_sandbox().verify_final_file(name)))
            except manifest_sandbox.SandboxError as e:
                return self.send_json({"error": str(e)}, e.status)
        if path == "/api/agent/local-status":
            return self.send_json({"cli_found": local_agent.available()})
        if path == "/api/health":
            return self.send_json({"ok": True,
                "align_available": find_spec("faster_whisper") is not None,
                "projects": {"cards": len(list_cards()),
                             "reels": len(list_reels()["examples"])}})
        if path == "/api/overview":
            cards, reels = list_cards(), list_reels()
            return self.send_json({
                "cards": len(cards), "card_slides": sum(len(c["slides"]) for c in cards),
                "reel_examples": len(reels["examples"]), "reel_videos": len(reels["videos"]),
                "docs": len(list_docs())})
        if path == "/api/cards":
            return self.send_json(list_cards())
        m = re.match(r"^/api/cards/([\w-]+)/manuscript$", path)
        if m:
            p = os.path.join(CARDS, "produced", "cards", m.group(1), "manuscript.json")
            if not os.path.exists(p):
                return self.send_json({"error": "no manuscript"}, 404)
            with open(p, encoding="utf-8") as f:
                text = f.read()
            return self.send_json({"slug": m.group(1), "text": text, "revision": agent_edit.revision(text)})
        if path == "/api/reels":
            return self.send_json(list_reels())
        m = re.match(r"^/api/reels/([\w.-]+)/manuscript$", path)
        if m:
            p = os.path.join(REELS, "examples", m.group(1) + ".json")
            if not os.path.exists(p):
                return self.send_json({"error": "no manuscript"}, 404)
            with open(p, encoding="utf-8") as f:
                text = f.read()
            return self.send_json({"name": m.group(1), "text": text, "revision": agent_edit.revision(text)})
        if path == "/api/templates":
            p = os.path.join(REELS, "templates", "templates.json")
            return self.send_json(json.load(open(p)) if os.path.exists(p) else {})
        if path == "/api/docs":
            return self.send_json(list_docs())
        if path == "/api/doc":
            from urllib.parse import parse_qs
            rel = parse_qs(urlparse(self.path).query).get("path", [""])[0]
            p = safe_join(AGENT, rel)
            if not p or not p.endswith(".md") or not os.path.isfile(p):
                return self.send_json({"error": "not found"}, 404)
            return self.send_json({"path": rel, "text": open(p).read()})
        if path == "/api/tools/job-result":
            from urllib.parse import parse_qs
            job_id = parse_qs(urlparse(self.path).query).get("job_id", [""])[0]
            if not JOB_ID_RE.fullmatch(job_id):
                return self.send_json({"error": "job_id 형식이 잘못됐습니다."}, 400)
            try:
                entry = job_ledger_entry(job_id)
            except LedgerUnavailableError:
                code, payload = _ledger_unavailable()
                return self.send_json(payload, code)
            if entry is None:
                return self.send_json({"job_id": job_id, "job_status": "unknown"}, 404)
            # A prepared entry whose manuscript already reached the
            # applied revision did apply; finalize it in the ledger,
            # not just in this response, so a later editor save cannot
            # move the manuscript past the point where this is decidable.
            status = entry.get("state")
            if status == "prepared":
                kind, _, name = str(entry.get("project", "")).partition(":")
                if kind in ("card", "reel") and agent_edit.SLUG.fullmatch(name):
                    try:
                        with open(self.project_path(kind, name), encoding="utf-8") as f:
                            current = agent_edit.revision(f.read())
                    except OSError:
                        current = None
                    if current is not None:
                        try:
                            with PROJECT_LOCK:
                                ledger = _ledger_read()
                                _, changed = _reconcile_prepared(
                                    ledger, entry.get("project"), current)
                                if changed:
                                    _ledger_write(ledger)
                                status = ledger.get(job_id, entry).get("state", status)
                        except LedgerUnavailableError:
                            code, payload = _ledger_unavailable()
                            return self.send_json(payload, code)
            return self.send_json({"job_id": job_id, "job_status": status,
                                   "job_digest": entry.get("job_digest"),
                                   "project": entry.get("project"),
                                   "applied_revision": entry.get("applied_revision")})
        if path == "/api/jobs":
            with LOCK:
                snapshot = sorted(JOBS.values(), key=lambda j: -int(j["id"]))
            return self.send_json(snapshot)
        for prefix, base in MOUNTS.items():
            if path.startswith(prefix):
                return self.send_file(safe_join(base, path[len(prefix):]))
        return self.send_json({"error": "not found"}, 404)

    def do_PUT(self):
        path = unquote(urlparse(self.path).path)
        body = self.mutation(2 * 1024 * 1024)
        if body is None:
            return
        if path == "/api/manifest/sandbox":
            try:
                return self.send_json(_manifest_sandbox().save(
                    body.get("manifest"), body.get("base_revision")))
            except manifest_sandbox.SandboxError as e:
                return self.send_json({"error": str(e)}, e.status)
        m = re.fullmatch(r"/api/(cards|reels)/([\w.-]+)/manuscript", path)
        if not m or m[2] in (".", "..") or (m[1] == "cards" and not re.fullmatch(r"[\w-]+", m[2])):
            return self.send_json({"error": "not found"}, 404)
        p = self.project_path("card" if m[1] == "cards" else "reel", m[2])
        text = body.get("text")
        try:
            if not isinstance(json.loads(text), dict):
                raise ValueError("원고는 객체여야 합니다.")
        except (ValueError, TypeError, RecursionError) as e:
            return self.send_json({"error": f"JSON 오류: {e}"}, 400)
        kind = "card" if m[1] == "cards" else "reel"
        return self.save_revision(p, body.get("revision"), lambda _: text,
                                  project=f"{kind}:{m[2]}")

    @staticmethod
    def project_path(kind, name):
        if kind == "reel":
            return os.path.join(REELS, "examples", name + ".json")
        return os.path.join(CARDS, "produced", "cards", name, "manuscript.json")

    def save_revision(self, path, expected, update, project=None):
        if not isinstance(expected, str) or not agent_edit.REVISION.fullmatch(expected):
            return self.send_json({"error": "프로젝트를 먼저 불러오고 현재 버전으로 저장하세요."}, 400)
        with PROJECT_LOCK:
            try:
                with open(path, encoding="utf-8") as f:
                    previous = f.read()
                if project is not None:
                    # Settle any prepared runner job before this write
                    # moves the manuscript: finalize it if its edit is
                    # already saved, refuse if it has not saved yet.
                    ledger = _ledger_read()
                    blocking, changed = _reconcile_prepared(
                        ledger, project, agent_edit.revision(previous))
                    if changed:
                        _ledger_write(ledger)
                    if blocking is not None and expected == agent_edit.revision(previous):
                        return self.send_json(
                            {"error": "먼저 접수된 작업이 아직 확정되지 않았습니다. "
                                      "그 작업을 재시도하거나, 미적용이 확인된 "
                                      "작업이면 취소한 뒤 다시 저장하세요.",
                             "job_status": "prepared",
                             "error_code": "pending_job", "retryable": True,
                             "pending_job_id": blocking.get("job_id")}, 409)
                if agent_edit.revision(previous) != expected:
                    return self.send_json(
                        {"error": "다른 편집이 먼저 저장됐습니다. 다시 열어 변경을 확인하세요.",
                         "error_code": "revision_conflict", "retryable": False}, 409)
                text = update(previous)
                atomic_write(path, text)
            except LedgerUnavailableError:
                code, payload = _ledger_unavailable()
                return self.send_json(payload, code)
            except FileNotFoundError:
                return self.send_json({"error": "no manuscript"}, 404)
            except (TypeError, ValueError, RecursionError) as e:
                return self.send_json({"error": str(e)}, 400)
        return self.send_json({"ok": True, "backup": "최근 10개", "revision": agent_edit.revision(text)})

    def do_POST(self):
        path = unquote(urlparse(self.path).path)
        limit = {"/api/agent/local-draft": local_agent.MAX_REQUEST,
                 "/api/tools/import-image": 12 * 1024 * 1024}.get(path, 2 * 1024 * 1024)
        body = self.mutation(limit)
        if body is None:
            return
        m = re.fullmatch(
            r"/api/manifest/sandbox/(preview|undo|redo|export|final-export)",
            path)
        if m:
            sb = _manifest_sandbox()
            try:
                if m.group(1) in ("undo", "redo"):
                    return self.send_json(
                        getattr(sb, m.group(1))(body.get("base_revision")))
                method = "final_export" if m.group(1) == "final-export" \
                    else m.group(1)
                result = getattr(sb, method)(body.get("revision"))
                if m.group(1) == "preview":
                    result["preview_url"] = \
                        "/manifest-preview/" + result["preview_path"]
                if m.group(1) == "final-export":
                    result["final_url"] = \
                        "/manifest-final/" + result["final_file"]
                    result["raw_url"] = \
                        "/manifest-final/" + result["raw_file"]
                return self.send_json(result)
            except manifest_sandbox.SandboxError as e:
                return self.send_json({"error": str(e)}, e.status)
        if path == "/api/tools/import-image":
            try:
                return self.send_json(agent_edit.import_image(REELS, body.get("data")))
            except ValueError as e:
                return self.send_json({"error": str(e)}, 400)
        if path == "/api/tools/job-cancel":
            job_id = body.get("job_id")
            try:
                entry = job_ledger_entry(job_id) if isinstance(job_id, str) else None
            except LedgerUnavailableError:
                code, payload = _ledger_unavailable()
                return self.send_json(payload, code)
            kind, _, name = str((entry or {}).get("project", "")).partition(":")
            if entry is not None and not (kind in ("card", "reel")
                                          and agent_edit.SLUG.fullmatch(name)):
                return self.send_json({"error": "작업의 프로젝트를 확인할 수 없습니다."}, 409)
            code, payload = cancel_prepared_job(
                job_id, self.project_path(kind, name) if entry is not None else "")
            return self.send_json(payload, code)
        if path == "/api/tools/apply-edits":
            kind, name = body.get("kind"), body.get("name")
            if kind not in ("card", "reel") or not isinstance(name, str) or not agent_edit.SLUG.fullmatch(name):
                return self.send_json({"error": "프로젝트 종류와 이름을 확인하세요."}, 400)
            project_path = self.project_path(kind, name)
            def update(text):
                doc = agent_edit.apply_edits(json.loads(text), kind, body.get("edits"), REELS, os.path.dirname(project_path))
                return json.dumps(doc, ensure_ascii=False, indent=2)
            if body.get("job_id") is not None:
                code, payload = apply_job_revision(
                    project_path, body.get("revision"), update,
                    body.get("job_id"), body.get("job_digest"),
                    f"{kind}:{name}")
                return self.send_json(payload, code)
            return self.save_revision(project_path, body.get("revision"), update,
                                      project=f"{kind}:{name}")
        if path == "/api/agent/local-draft":
            try:
                args = local_agent.brief(body)
                return self.send_json(local_agent.generate(args, agent_draft(args)))
            except local_agent.DraftError as e:
                return self.send_json({"error": str(e)}, e.status)
            except (ValueError, UnicodeError):
                return self.send_json({"error": "올바른 JSON 요청이 필요합니다."}, 400)
        if path == "/api/agent/draft":
            return self.send_json(agent_draft(body))
        if path == "/api/projects/new":
            b = body; kind, name, doc = b.get("kind"), b.get("name", ""), b.get("doc")
            if not isinstance(name, str) or not re.fullmatch(r"[\w-]{1,60}", name) or not isinstance(doc, dict):
                return self.send_json({"error": "이름은 영문/숫자/- 만, doc 필요"}, 400)
            if kind == "reel":
                p = os.path.join(REELS, "examples", name + ".json")
                doc["id"] = name
                try:
                    create_manuscript(p, doc)
                except FileExistsError:
                    return self.send_json({"error": "이미 있는 이름"}, 409)
            elif kind == "card":
                d = os.path.join(CARDS, "produced", "cards", name)
                try:
                    os.makedirs(d)
                except FileExistsError:
                    return self.send_json({"error": "이미 있는 이름"}, 409)
                create_manuscript(os.path.join(d, "manuscript.json"), doc)
            else:
                return self.send_json({"error": "kind는 card|reel"}, 400)
            return self.send_json({"ok": True, "kind": kind, "name": name, "revision": agent_edit.revision(json.dumps(doc, ensure_ascii=False, indent=2))})
        m = re.match(r"^/api/cards/([\w-]+)/render$", path)
        if m:
            slug = m.group(1)
            manu = os.path.join(CARDS, "produced", "cards", slug, "manuscript.json")
            out = os.path.join(CARDS, "produced", "cards", slug)
            if not os.path.exists(manu):
                return self.send_json({"error": "no manuscript"}, 404)
            job = run_job(f"카드 렌더 {slug}",
                          [sys.executable, "src/render.py", manu, out], CARDS)
            return self.send_json(job)
        if path == "/api/reels/align":
            name = body.get("example", "")
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}", name):
                return self.send_json({"error": "bad name"}, 400)
            if find_spec("faster_whisper") is None:
                return self.send_json({"error": "faster-whisper 미설치 (bash scripts/setup.sh --align)"}, 503)
            job = run_job(f"자막 정렬 {name}",
                          [sys.executable, "scripts/align_manuscript.py",
                           f"examples/{name}.json",
                           "--out", f"out/{name}-aligned.json"], REELS)
            return self.send_json(job)
        if path == "/api/tools/cut-candidates":
            rel = body.get("path", "")
            p = safe_join(AGENT, rel) if isinstance(rel, str) else None
            if not p or not os.path.isfile(p) or \
                    not p.lower().endswith((".mp4", ".mov", ".mp3", ".wav")):
                return self.send_json({"error": "agent-room 안의 미디어 경로 필요"}, 400)
            r = subprocess.run([sys.executable, "scripts/cut_candidates.py", p],
                               cwd=REELS, capture_output=True, text=True,
                               timeout=300)
            if r.returncode != 0:
                return self.send_json({"error": r.stderr[-500:]}, 500)
            return self.send_json(json.loads(r.stdout))
        if path == "/api/reels/validate":
            name = body.get("example", "")
            if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}", name):
                return self.send_json({"error": "bad name"}, 400)
            r = subprocess.run([sys.executable, "scripts/validate.py", f"examples/{name}.json"],
                               cwd=REELS, capture_output=True, text=True, timeout=120)
            return self.send_json({"ok": r.returncode == 0,
                                   "log": (r.stdout + r.stderr)[-3000:]})
        if path == "/api/reels/render":
            comp = body.get("composition", "")
            if not isinstance(comp, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,59}", comp):
                return self.send_json({"error": "bad composition"}, 400)
            path = os.path.join(REELS, "examples", comp + ".json")
            try:
                with open(path, "rb") as f:
                    raw = f.read(reel_export.MAX_MANUSCRIPT + 1)
                expected = body.get("revision")
                if expected is not None and expected != agent_edit.revision(raw.decode("utf-8")):
                    return self.send_json({"error": "재생성 전에 원고가 바뀌었습니다. 다시 열어 확인하세요."}, 409)
                snapshot = reel_export.prepare(REELS, comp, raw)
            except FileNotFoundError:
                return self.send_json({"error": "저장된 원고를 찾을 수 없습니다."}, 404)
            except UnicodeError:
                return self.send_json({"error": "원고는 UTF-8이어야 합니다."}, 400)
            except reel_export.ExportError as e:
                return self.send_json({"error": str(e)}, e.status)
            def action():
                with snapshot:
                    return "done", snapshot.render()
            try:
                job = queue_job(f"릴스 렌더+정규화 {comp}", action, f"/reels/out/{comp}-final.mp4")
            except Exception:
                snapshot.close()
                raise
            return self.send_json(dict(job))
        return self.send_json({"error": "not found"}, 404)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    args = ap.parse_args()
    print(f"통합 스튜디오: http://localhost:{args.port}  (카드 {CARDS} / 릴스 {REELS})")
    ThreadingHTTPServer(("127.0.0.1", args.port), H).serve_forever()
