#!/usr/bin/env python3
"""P0 자막 정렬 — faster-whisper 단어 시각을 기존 자막 토큰에 매칭한다.

원칙(dot 합의 2026-12-20, TOOL-ADOPTION.md):
- TTS 타임스탬프가 있으면 먼저 사용 (이 스크립트는 없을 때의 경로)
- BGM 없는 보이스에 faster-whisper CPU int8, 인식문은 자막에 복사하지 않고
  기존 caption 토큰과 매칭해 시각만 가져온다.
- 숫자·영문 표기 차이(예: 자막 "32B" ↔ 발화 "삼십이 비")로 매칭이 깨지면
  구절 자막으로 하향하라고 표시한다 (phrase_fallback=true).
사용: python3 align_words.py <voice.mp3> "<caption>" [--model small] [--offset 0.12]
출력: JSON {words:[{w,start,end,matched}], match_rate, phrase_fallback, metrics}
"""
import argparse, difflib, json, re, resource, sys, time


def norm(s):
    return re.sub(r"[^0-9a-z가-힣]", "", s.lower())


# 숫자·약어 발화형 대조 (dot 지적 2026-12-20): 자막 "32B" ↔ 발화 "삼십이 비"처럼
# 표기가 달라도 알려진 발화형이면 매칭으로 인정하고, 모르면 구절 하향 판단에 쓴다.
_DIGITS = ["영", "일", "이", "삼", "사", "오", "육", "칠", "팔", "구"]
_UNITS = [("", "천"), ("", "백"), ("", "십"), ("", "")]


def read_int(n):
    if n == 0:
        return "영"
    out, s = "", str(n)
    for i, ch in enumerate(s):
        d, place = int(ch), len(s) - 1 - i
        if d == 0:
            continue
        unit = ["", "십", "백", "천", "만"][place] if place < 5 else ""
        out += ("" if d == 1 and place in (1, 2, 3) else _DIGITS[d]) + unit
    return out


_ABBREV = {"gb": ["기가바이트", "기가"], "b": ["비"], "ram": ["램"],
           "vm": ["가상머신", "브이엠"], "irp": ["아이알피"],
           "ai": ["에이아이"], "%": ["퍼센트"], "gpu": ["지피유"]}


def spoken_variants(token):
    """자막 토큰의 가능한 발화형 집합 (정규화 형태)."""
    t = norm(token)
    variants = {t}
    m = re.fullmatch(r"(\d+)(?:\.(\d+))?([a-z%]+)?(.*)", t)
    if m:
        num = read_int(int(m.group(1)))
        if m.group(2):
            num += "점" + "".join(_DIGITS[int(c)] for c in m.group(2))
        unit = m.group(3) or ""
        suffix = m.group(4) or ""
        for u in _ABBREV.get(unit, [unit] if unit else [""]):
            variants.add(num + u + suffix)
            variants.add(m.group(1) + u + suffix)
    for abbr, readings in _ABBREV.items():
        if t.startswith(abbr):
            for r in readings:
                variants.add(r + t[len(abbr):])
    return variants


def merge_split_numbers(heard):
    """인식 토큰 분리 병합: "2" + ".5GB예요" -> "2.5GB예요" (실측 scene3)."""
    out = []
    for h in heard:
        if out and h["word"].startswith("."):
            out[-1] = {**out[-1], "word": out[-1]["word"] + h["word"],
                       "end": h["end"]}
        else:
            out.append(dict(h))
    return out


def align(caption_tokens, heard):
    heard = merge_split_numbers(heard)
    # 인식 병합 분리: "시험해보세요" ↔ 자막 "시험해 보세요" (실측 scene3)
    cap_norms = [norm(t) for t in caption_tokens]
    expanded = []
    for h in heard:
        hn = norm(h["word"])
        pair = next((i for i in range(len(cap_norms) - 1)
                     if cap_norms[i] + cap_norms[i + 1] == hn), None)
        if pair is not None and hn not in cap_norms:
            mid = h["start"] + (h["end"] - h["start"]) * \
                len(cap_norms[pair]) / max(len(hn), 1)
            expanded.append({**h, "word": caption_tokens[pair], "end": mid})
            expanded.append({**h, "word": caption_tokens[pair + 1],
                             "start": mid})
        else:
            expanded.append(h)
    heard = expanded
    """heard: [{word,start,end}] -> caption 토큰별 시각. 매칭 실패 토큰은 보간."""
    cap_n = [norm(t) for t in caption_tokens]
    heard_n = [norm(h["word"]) for h in heard]
    # 발화형이 일치하는 자막 토큰은 인식 토큰 표기로 치환해 equal로 만든다
    cap_variants = [spoken_variants(t) for t in caption_tokens]
    for i, variants in enumerate(cap_variants):
        if cap_n[i] not in heard_n:
            hit = next((h for h in heard_n if h in variants), None)
            if not hit:  # 조사·어미 차이 허용 (예요/에요, 에선/에서는)
                hit = next((h for h in heard_n for v in variants
                            if len(v) >= 2 and abs(len(h) - len(v)) <= 2
                            and (h.startswith(v[:2]) and v.startswith(h[:2]))
                            and h[:2] == v[:2] and
                            (h.startswith(v) or v.startswith(h)
                             or h[:-2] == v[:-2])), None)
            if hit:
                cap_n[i] = hit
    sm = difflib.SequenceMatcher(a=cap_n, b=heard_n, autojunk=False)
    out = [None] * len(caption_tokens)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                h = heard[j1 + k]
                out[i1 + k] = {"w": caption_tokens[i1 + k],
                               "start": round(h["start"], 3),
                               "end": round(h["end"], 3), "matched": True}
        elif tag == "replace" and (i2 - i1) == (j2 - j1):
            # 같은 개수 교체(숫자 표기 차이 등): 시각은 쓰되 matched=False 표시
            for k in range(i2 - i1):
                h = heard[j1 + k]
                out[i1 + k] = {"w": caption_tokens[i1 + k],
                               "start": round(h["start"], 3),
                               "end": round(h["end"], 3), "matched": False}
    # 남은 빈칸 보간: 앞 토큰 end ~ 뒤 토큰 start 사이 균등 분배
    total_end = heard[-1]["end"] if heard else 0.0
    i = 0
    while i < len(out):
        if out[i] is not None:
            i += 1
            continue
        j = i
        while j < len(out) and out[j] is None:
            j += 1
        t0 = out[i - 1]["end"] if i > 0 else (heard[0]["start"] if heard else 0.0)
        t1 = out[j]["start"] if j < len(out) else total_end
        step = max((t1 - t0) / (j - i), 0.05)
        for k in range(i, j):
            out[k] = {"w": caption_tokens[k],
                      "start": round(t0 + step * (k - i), 3),
                      "end": round(t0 + step * (k - i + 1), 3),
                      "matched": False}
        i = j
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("audio")
    ap.add_argument("caption")
    ap.add_argument("--model", default="small")
    ap.add_argument("--offset", type=float, default=0.0,
                    help="장면 안에서 보이스 시작 시각(초). 단어 시각에 더한다")
    ap.add_argument("--language", default="ko")
    a = ap.parse_args()

    from faster_whisper import WhisperModel
    t0 = time.time()
    model = WhisperModel(a.model, device="cpu", compute_type="int8")
    load_s = time.time() - t0
    t1 = time.time()
    segments, info = model.transcribe(a.audio, language=a.language,
                                      word_timestamps=True, vad_filter=True,
                                      # 고유명사 용어집: 자막의 영문 토큰을 힌트로
                                      # (Qwen3가 Q134b로 깨지던 실측 수정)
                                      initial_prompt=" ".join(sorted(set(
                                          __import__("re").findall(
                                              r"[A-Za-z][A-Za-z0-9]*",
                                              a.caption)))) or None)
    heard = []
    for seg in segments:
        for w in seg.words or []:
            heard.append({"word": w.word.strip(),
                          "start": w.start + a.offset,
                          "end": w.end + a.offset,
                          "prob": round(w.probability, 3)})
    infer_s = time.time() - t1
    tokens = a.caption.split()
    words = align(tokens, heard)
    matched = sum(1 for w in words if w["matched"])
    rate = matched / len(words) if words else 0.0
    print(json.dumps({
        "audio": a.audio, "model": a.model, "language": info.language,
        "heard": heard, "words": words,
        "match_rate": round(rate, 3),
        # 매칭률 0.6 미만이면 단어팝 대신 구절 자막으로 하향 (dot 합의)
        "phrase_fallback": rate < 0.6,
        "metrics": {"model_load_s": round(load_s, 2),
                    "infer_s": round(infer_s, 2),
                    "audio_s": round(info.duration, 2),
                    "peak_rss_mb": round(
                        resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024)},
    }, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
