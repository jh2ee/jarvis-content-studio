#!/usr/bin/env python3
"""원고 전체 자막 정렬 — 장면별 보이스를 faster-whisper로 정렬해 words 교체.

사용: .venv-fw/bin/python scripts/align_manuscript.py examples/ram-v7.json \
        [--out out/ram-v7-aligned.json] [--model small]
모델은 한 번만 로드한다. 기존 words(비례 추정)와의 시작 시각 차이를 리포트한다.
phrase_fallback 장면은 words를 교체하지 않고 caption_style 구절 하향을 표시한다.
"""
import argparse, json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align_words import align


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("manuscript")
    ap.add_argument("--out")
    ap.add_argument("--model", default="small")
    a = ap.parse_args()
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    doc = json.load(open(a.manuscript))
    from faster_whisper import WhisperModel
    t0 = time.time()
    model = WhisperModel(a.model, device="cpu", compute_type="int8")
    print(f"모델 로드 {time.time()-t0:.1f}s ({a.model} int8 CPU)")
    report = []
    for i, sc in enumerate(doc["scenes"]):
        voice = sc.get("voice") or {}
        src = voice.get("src")
        if not src or not sc.get("caption"):
            report.append((i, "보이스 없음 — 건너뜀", None, None))
            continue
        path = os.path.join(root, "public", src)
        offset = voice.get("at", 0.0)
        t1 = time.time()
        segments, info = model.transcribe(path, language="ko",
                                          word_timestamps=True, vad_filter=True,
                                      # 고유명사 용어집: 자막의 영문 토큰을 힌트로
                                      # (Qwen3가 Q134b로 깨지던 실측 수정)
                                      initial_prompt=" ".join(sorted(set(
                                          __import__("re").findall(
                                              r"[A-Za-z][A-Za-z0-9]*",
                                              sc["caption"])))) or None)
        heard = [{"word": w.word.strip(), "start": w.start + offset,
                  "end": w.end + offset}
                 for seg in segments for w in (seg.words or [])]
        words = align(sc["caption"].split(), heard)
        rate = sum(1 for w in words if w["matched"]) / len(words)
        old = sc.get("words") or []
        diffs = [abs(n["start"] - o["start"])
                 for n, o in zip(words, old) if o.get("start") is not None]
        max_diff = max(diffs) if diffs else None
        if rate >= 0.6:
            sc["words"] = [{k: w[k] for k in ("w", "start", "end")}
                           for w in words]
            sc["words_source"] = f"faster-whisper-{a.model}"
        else:
            sc["words_source"] = "phrase-fallback(매칭률 부족, 기존 유지)"
        report.append((i, f"매칭률 {rate:.2f}", max_diff,
                       round(time.time() - t1, 1)))
    for i, msg, md, sec in report:
        print(f"scene{i}: {msg}"
              + (f", 기존 추정과 최대 시작차 {md:.2f}s" if md is not None else "")
              + (f", 추론 {sec}s" if sec else ""))
    out = a.out or a.manuscript.replace(".json", "-aligned.json")
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    json.dump(doc, open(out, "w"), ensure_ascii=False, indent=1)
    print("저장:", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
