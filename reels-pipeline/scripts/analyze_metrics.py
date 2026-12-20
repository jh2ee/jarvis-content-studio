#!/usr/bin/env python3
"""게시 후 성과 -> 템플릿 개선 루프: 시퀀스/후크별 중앙값 집계, 하위 템플릿 플래그."""
import csv, statistics, collections, sys
rows=[r for r in csv.DictReader(open(sys.argv[1] if len(sys.argv)>1 else 'metrics/metrics.csv')) if r.get('views') not in ('',None,'0')]
if not rows: print("데이터 없음 — 게시 후 metrics.csv에 기록"); sys.exit(0)
for key in ('sequence','changed_variable'):
    g=collections.defaultdict(list)
    for r in rows: g[r[key]].append(r)
    print(f"== {key} ==")
    for k,rs in g.items():
        med=lambda f: statistics.median(float(r[f] or 0) for r in rs)
        print(f"{k}: n={len(rs)} 조회중앙값={med('views'):.0f} 3초잔존={med('retention_3s_pct'):.0f}% "
              f"저장률={med('saves')/max(med('views'),1)*100:.1f}% 프로필전환={med('profile_visits')/max(med('views'),1)*100:.1f}% "
              f"팔로우={med('follows'):.0f}")
print("개선 규칙: 3초잔존 하위 25% 후크는 교체, 저장률 상위 시퀀스는 주 2회 이상 반복, 댓글 키워드 0이면 CTA 자료/문구 재설계")
