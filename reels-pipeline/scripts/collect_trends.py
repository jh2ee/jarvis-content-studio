#!/usr/bin/env python3
"""터진 릴스 수집·분석 파이프라인.

입력: trend-data/seeds.json  [{domain, url}, ...]
      (후보 발굴은 social.search engagement 랭킹 / 큐레이션 계정 posts로
       사람이 골라 seeds에 넣는다. 자동 발굴은 하지 않는다.)
수집: instagram-cli post (공개 지표·오디오 종류·캡션) +
      media-understanding (저장된 transcript / on_screen_text / 서사 요약)
출력: trend-data/reels.json  — 분석 스키마 레코드 (원문 캡션·전사는 저장하지
      않고 추출 특징만 저장), stdout에 분야별 집계.

스키마 (레코드 1건):
  domain, url, username, follower_count, likes, comments, play_count,
  likes_per_follower, comments_per_like, plays_per_follower,
  audio: {type: licensed_music|original|unknown, title}   # 효과음 자체는 아님
  caption: {chars, lines, hashtags, cta_flags[], has_number_in_first_line,
            has_date_or_place_block}
  speech: {transcript_chars, sentences, est_seconds_at_6cps,
           hook_chars, hook_has_number, cta_position_ratio|null,
           repeated_sentence_max} | null   # 타임스탬프 없음 → 위치는 글자 비율
  on_screen: {text_items, avg_chars, has_number, first_item_chars}
  format_tags[]        # 서사 요약 키워드 기반 추정 (paper-chart 등)
  manual: {            # 영상 시청 없이는 불가 — 사람이 채우는 칸, 기본 null
    sfx_cues: [{at_sec, moment, sound}],       # moment: hook|cut|reveal|error|cta...
    cuts: {count, avg_len_sec, transitions[]}, # hard|whip|zoom|flash|glitch|slide
    captions: {position, size_px_1080w, animation, word_pop: bool},
    structure: {hook_end_sec, twist_at_ratio, cta_at_ratio, total_sec}}

한계: 저장된 이해 데이터에는 타임스탬프·컷·효과음·자막 애니메이션이 없다.
그 항목은 manual 칸을 릴스를 직접 보며 채워야 하며, 이 스크립트는
캡션·전사·화면 텍스트·공개 지표로 가능한 범위만 자동 기록한다.
429를 만나면 즉시 중단한다 (커넥터 규칙).
"""
import json, re, statistics, subprocess, sys, collections, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
CLI = "/opt/hatch/bin/instagram-cli"
CTA_WORDS = {"comment_keyword": r"댓글", "save": r"저장", "share": r"공유|보내",
             "follow": r"팔로우", "dm": r"DM|디엠", "link": r"링크|프로필"}
HOOK_PATTERNS = [("loss", r"손해|놓치|잃|안 하면|모르면|후회"),
                 ("substitute", r"대신|무료|공짜"),
                 ("deadline", r"마감|까지|지나면|늦|딱 \d+일|이번 주"),
                 ("secret", r"속보|쉿|우리끼리|아무도|몰랐"),
                 ("identity", r"직장인|사회초년생|상위|꼭 알아|신혼|부모")]
FORMAT_HINTS = [("paper-chart", r"paper|hand-drawn|marker|white sheet"),
                ("talking-head", r"speaks? (directly )?to (the )?camera|talking"),
                ("screen-record", r"screen recording|screen capture|dropdown|interface"),
                ("split-vs", r"side-by-side|split|left.*right|two women|two men"),
                ("venue-tour", r"storefront|exterior|inside|tour|visit|entrance"),
                ("voiceover", r"voiceover|narrat")]

def cli(*args):
    r = subprocess.run([CLI, *args], capture_output=True, text=True)
    # 주의: 성공 JSON의 서명 URL/ID에도 "429" 숫자열이 흔하다. 실제 오류
    # 응답(비정상 종료 + 429 문구)일 때만 rate limit으로 본다.
    if r.returncode != 0 and "429" in (r.stdout + r.stderr):
        sys.exit("429 rate limit — 수집 중단 (커넥터 규칙)")
    if r.returncode != 0:
        print("WARN cli fail", args[:1], r.stderr[:200], file=sys.stderr)
        return None
    return json.loads(r.stdout)

def account_id():
    d = cli("accounts")
    return d["accounts"][0]["user_fbid"]

def features(post, und):
    cap = post.get("post_caption") or ""
    first = cap.split("\n")[0]
    rec = {
        "url": post["url"], "username": post.get("username"),
        "follower_count": post.get("follower_count"),
        "likes": post.get("likes"), "comments": post.get("comments"),
        "play_count": post.get("play_count"),
        "audio": {"type": post.get("audio_type") or "unknown",
                  "title": (post.get("licensed_audio") or {}).get("title")},
        "caption": {
            "chars": len(cap), "lines": cap.count("\n") + 1 if cap else 0,
            "hashtags": len(re.findall(r"#\S+", cap)),
            "cta_flags": [k for k, p in CTA_WORDS.items() if re.search(p, cap)],
            "has_number_in_first_line": bool(re.search(r"\d", first)),
            "has_date_or_place_block": bool(re.search(r"📍|📆|⏰|💸", cap)),
        },
        "speech": None, "on_screen": None, "format_tags": [],
        "manual": {"sfx_cues": None, "cuts": None, "captions": None,
                   "structure": None},
    }
    f = rec["follower_count"] or 0
    if f:
        rec["likes_per_follower"] = round((rec["likes"] or 0) / f, 4)
        if rec["play_count"]:
            rec["plays_per_follower"] = round(rec["play_count"] / f, 2)
    if rec["likes"]:
        rec["comments_per_like"] = round((rec["comments"] or 0) / rec["likes"], 3)
    if und:
        tr = (und.get("transcript") or "").replace("S1:", "").strip()
        if tr:
            sents = [s.strip() for s in re.split(r"[.!?\n]", tr) if s.strip()]
            cta_at = None
            for w in ("댓글", "팔로우", "저장", "공유", "링크"):
                i = tr.rfind(w)
                if i >= 0:
                    cta_at = round(i / len(tr), 3); break
            rec["speech"] = {
                "transcript_chars": len(tr), "sentences": len(sents),
                "est_seconds_at_6cps": round(len(tr) / 6, 1),
                "hook_chars": len(sents[0]) if sents else 0,
                "hook_has_number": bool(sents and re.search(r"\d", sents[0])),
                "cta_position_ratio": cta_at,
                "repeated_sentence_max": max(collections.Counter(sents).values(), default=0),
            }
        ost = und.get("on_screen_text") or []
        if ost:
            rec["on_screen"] = {
                "text_items": len(ost),
                "avg_chars": round(statistics.mean(len(t) for t in ost), 1),
                "has_number": any(re.search(r"\d", t) for t in ost),
                "first_item_chars": len(ost[0]),
            }
        narr = (und.get("narrative_summary") or "") + " " + (und.get("semantic_understanding") or "")[:800]
        rec["format_tags"] = [k for k, p in FORMAT_HINTS if re.search(p, narr, re.I)]
        hook_src = first + " " + (ost[0] if ost else "") + " " + tr[:60]
        rec["hook_patterns"] = [k for k, p in HOOK_PATTERNS if re.search(p, hook_src)]
    return rec

def main():
    seeds = json.load(open(ROOT / "trend-data/seeds.json"))["seeds"]
    acct = account_id()
    posts = {}
    for s in seeds:
        d = cli("post", "--account-id", acct, "--url", s["url"])
        if d and d.get("posts"):
            posts[s["url"]] = d["posts"][0]
        print("post", s["domain"], s["url"].rstrip("/").split("/")[-1],
              "ok" if s["url"] in posts else "FAIL")
    und = {}
    ids = [p["post_id"] for p in posts.values()]
    for i in range(0, len(ids), 8):
        d = cli("media-understanding", "--account-id", acct,
                "--media-ids", ",".join(ids[i:i + 8]))
        for m in (d or {}).get("media", []):
            und[m["media_id"]] = m
    recs = []
    for s in seeds:
        p = posts.get(s["url"])
        if not p:
            continue
        r = features(p, und.get(p["post_id"]))
        r["domain"] = s["domain"]
        recs.append(r)
    out = {"collected": len(recs), "records": recs}
    json.dump(out, open(ROOT / "trend-data/reels.json", "w"),
              ensure_ascii=False, indent=1)
    # 분야별 집계
    for dom in sorted({r["domain"] for r in recs}):
        rs = [r for r in recs if r["domain"] == dom]
        med = lambda k: (round(statistics.median([r[k] for r in rs if r.get(k) is not None]), 3)
                         if any(r.get(k) is not None for r in rs) else None)
        print(f"\n== {dom} n={len(rs)} likes_med={med('likes')} "
              f"plays_med={med('play_count')} likes/follower_med={med('likes_per_follower')} "
              f"comments/like_med={med('comments_per_like')}")
        print(" audio:", collections.Counter(r["audio"]["type"] for r in rs))
        print(" format:", collections.Counter(t for r in rs for t in r["format_tags"]))
        print(" hook:", collections.Counter(t for r in rs for t in r.get("hook_patterns", [])))
        print(" caption CTA:", collections.Counter(t for r in rs for t in r["caption"]["cta_flags"]))
        sp = [r["speech"] for r in rs if r["speech"]]
        if sp:
            print(f" speech n={len(sp)} est_sec_med={statistics.median(s['est_seconds_at_6cps'] for s in sp)} "
                  f"sentences_med={statistics.median(s['sentences'] for s in sp)} "
                  f"hook_chars_med={statistics.median(s['hook_chars'] for s in sp)}")
        os_ = [r["on_screen"] for r in rs if r["on_screen"]]
        if os_:
            print(f" on_screen n={len(os_)} items_med={statistics.median(o['text_items'] for o in os_)} "
                  f"avg_chars_med={statistics.median(o['avg_chars'] for o in os_)}")

if __name__ == "__main__":
    main()
