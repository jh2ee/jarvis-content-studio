#!/usr/bin/env python3
"""capture_slots — 캡처 슬롯 교체 메커니즘 (2026-12-19 캡처 슬롯 스프린트).

규칙 (lee 기준: 타이포만으로 때우지 말고 실제 이미지, slop이면 폐기):
- `assets/captures/<slot>.png|jpg` 파일이 존재하면 그 슬롯은 filled다.
  원고 생성(produce_cards)은 생성 이미지 대신 그 캡처를 쓰고
  asset_kind='실제캡처', evidence_claim='실증'으로 표기하며
  해당 장의 AI 표기(ai_label)를 뺀다. 캡처는 배경으로 묻지 않고
  layouts의 capture_panel(원본 비율 유지, 스크림 없음)로 그린다.
- 파일이 없으면 empty: 일러스트(AI 생성)로만 쓰고 게이트가 경고 +
  게시 전 교체 백로그를 강제한다. 실증 주장은 게이트가 거부한다.
- 이 모듈의 sync()가 capture-slots.json 상태와 asset-registry.json의
  real_capture 항목을 파일 존재 여부로 자동 갱신한다. produce_cards와
  render가 실행 전에 sync를 호출하므로, 캡처 파일을 넣고 다시 돌리면
  원고/렌더/게이트가 한꺼번에 교체된다. 수동 실행:
      python3 src/capture_slots.py          # 동기화 + 상태 표 출력
      python3 src/capture_slots.py --check  # 쓰지 않고 불일치만 검사
- 캡처 지시서는 assets/captures/INSTRUCTIONS.md 참조.
"""
import hashlib, json, os, sys
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CAPTURE_DIR = os.path.join(ROOT, "assets", "captures")
SLOTS_PATH = os.path.join(ROOT, "assets", "capture-slots.json")
REGISTRY_PATH = os.path.join(ROOT, "assets", "asset-registry.json")
EXTS = (".png", ".jpg", ".jpeg")
KST = timezone(timedelta(hours=9))


def load_slots():
    return json.load(open(SLOTS_PATH))


def find_capture(slot):
    """assets/captures/<slot>.png|jpg 존재 시 파일명, 없으면 None.
    둘 이상이면 어느 게 정본인지 모르므로 에러로 멈춘다."""
    found = [slot + e for e in EXTS
             if os.path.isfile(os.path.join(CAPTURE_DIR, slot + e))]
    if len(found) > 1:
        raise SystemExit(f"캡처 슬롯 '{slot}'에 파일이 {len(found)}개다 "
                         f"({found}) — 하나만 남겨라")
    return found[0] if found else None


def _probe(path):
    from PIL import Image
    with Image.open(path) as im:
        im.verify()
    with Image.open(path) as im:
        w, h = im.size
    data = open(path, "rb").read()
    return {"width": w, "height": h, "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest()[:16],
            "file_mtime_kst": datetime.fromtimestamp(
                os.path.getmtime(path), KST).strftime("%Y-%m-%d %H:%M KST")}


def sync(write=True):
    """파일 존재 여부로 슬롯 상태 + 레지스트리를 갱신. (slots, changed) 반환."""
    if not os.path.exists(SLOTS_PATH) and not os.path.exists(REGISTRY_PATH) and not os.path.isdir(CAPTURE_DIR):
        return {}, []  # Public checkout has no private capture assets.
    slots = load_slots()
    registry = json.load(open(REGISTRY_PATH))
    changed = []
    for slot, info in slots.items():
        if slot.startswith("_"):
            continue
        fname = find_capture(slot)
        if fname:
            meta = _probe(os.path.join(CAPTURE_DIR, fname))
            new = {"status": "filled", "file": f"captures/{fname}", **meta}
            if meta["width"] < 720:
                print(f"WARN: {slot} 캡처 폭 {meta['width']}px — "
                      "카드에서 증거 숫자가 뭉갤 수 있다 (1080px 이상 권장)")
        else:
            new = {"status": "empty"}
        for k in ("status", "file", "width", "height", "bytes",
                  "sha256", "file_mtime_kst"):
            if info.get(k) != new.get(k):
                changed.append(f"{slot}.{k}: {info.get(k)} -> {new.get(k)}")
            if k in new:
                info[k] = new[k]
            else:
                info.pop(k, None)
        # 레지스트리: real_capture 항목은 슬롯 파일과 1:1로 맞춘다
        for name in [n for n, m in registry.items()
                     if isinstance(m, dict) and m.get("capture_slot") == slot]:
            if name != fname:
                changed.append(f"registry: {name} 제거 (슬롯 파일 아님)")
                del registry[name]
        if fname:
            entry = {
                "asset_id": slot,
                "asset_kind": "실제캡처",
                "capture_method": info.get("capture_method",
                                           "실제 화면 캡처"),
                "capture_slot": slot,
                "defects": [],
                "source": "real_capture",
                "tags": info.get("tags", []),
            }
            if registry.get(fname) != entry:
                changed.append(f"registry: {fname} real_capture 등록/갱신")
                registry[fname] = entry
    if write and changed:
        json.dump(slots, open(SLOTS_PATH, "w"),
                  ensure_ascii=False, indent=1, sort_keys=True)
        json.dump(registry, open(REGISTRY_PATH, "w"),
                  ensure_ascii=False, indent=1, sort_keys=True)
    return slots, changed


def capture_filename(slot):
    """동기화 후 슬롯이 filled면 캡처 파일명, 아니면 None."""
    info = load_slots().get(slot) or {}
    if info.get("status") == "filled" and info.get("file"):
        return os.path.basename(info["file"])
    return None


def main():
    check = "--check" in sys.argv
    slots, changed = sync(write=not check)
    for c in changed:
        print(("STALE: " if check else "SYNC: ") + c)
    print(f"{'slot':32} {'status':7} file")
    for slot, info in sorted(slots.items()):
        if slot.startswith("_"):
            continue
        print(f"{slot:32} {info.get('status'):7} "
              f"{info.get('file', '-')}  ({info.get('need', '')})")
    if check and changed:
        print("불일치 있음 — python3 src/capture_slots.py 로 동기화하라")
        sys.exit(1)


if __name__ == "__main__":
    main()
