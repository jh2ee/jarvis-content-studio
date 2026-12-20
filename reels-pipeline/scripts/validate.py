#!/usr/bin/env python3
"""Manuscript gate: source policy + editing-skill minimums.
Fails render if: generated media > 1/3 of scenes, media without
kind/rights, scene without caption, no sfx cues at all, hook scene
missing, transition monotony (same transition > 3x)."""
import json, sys, collections

def check(path):
    m = json.load(open(path)); scenes = m["scenes"]; errs = []
    gen = [s for s in scenes if s.get("media", {}).get("kind") == "generated"]
    total_dur = sum(s["dur"] for s in scenes)
    gen_dur = sum(s["dur"] for s in gen)
    if len(gen) > len(scenes) / 3 or gen_dur > total_dur / 3:
        errs.append(f"AI 생성 {len(gen)}장면/{gen_dur:.1f}s — 장수·노출시간 1/3 초과 (slop 게이트)")
    if scenes and scenes[0].get("media", {}).get("kind") == "generated":
        errs.append("훅 장면 AI 생성 금지")
    for i, s in enumerate(scenes):
        if not s.get("caption"): errs.append(f"scene{i}: 자막 없음")
        med = s.get("media")
        if med and not (med.get("kind") and med.get("rights")):
            errs.append(f"scene{i}: media kind/rights 누락")
        if s["type"] != "cta" and not s.get("source"):
            errs.append(f"scene{i}: 핵심 주장 출처(source) 없음")
    if not any(s.get("sfx") for s in scenes): errs.append("효과음 큐 전무")
    # excerpt projects (verification/grammar samples) are not publishable
    # manuscripts: only the hook-first rule is waived, all other gates hold.
    if scenes[0]["type"] != "hook" and not m.get("excerpt"):
        errs.append("첫 장면이 hook 아님")
    trans = collections.Counter(s.get("transition") for s in scenes[1:])
    for t, c in trans.items():
        if c > 3: errs.append(f"전환 '{t}' {c}회 반복 — 단조로움")

    for i, s in enumerate(scenes):
        if s["type"]=="cta" and s.get("cta",{}).get("keyword") and not m.get("cta_material_ready"):
            errs.append(f"scene{i}: CTA 자료 미준비(cta_material_ready 없음) — 자료 준비 전 게시 금지")
        if s["type"]=="counter" and not s.get("counter",{}).get("sub"):
            errs.append(f"scene{i}: counter 조건(sub) 없음 — 최대 수치 단독 표시 금지")
        if s["type"]=="hook" and not s.get("source"):
            errs.append(f"scene{i}: hook 주장 출처 없음 — 최대 혜택을 손실로 바꾸지 말 것")
    total = sum(s["dur"] for s in scenes)
    print(f"{path}: {len(scenes)} scenes, {total:.1f}s, "
          f"sfx cues={sum(len(s.get('sfx',[])) for s in scenes)}, generated={len(gen)}")
    if errs:
        print("FAIL:"); [print(" -", e) for e in errs]; return 1
    print("PASS"); return 0

if __name__ == "__main__":
    sys.exit(max(check(p) for p in sys.argv[1:]))
