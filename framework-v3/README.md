# framework-v3 — 카드뉴스 레이아웃 엔진

v1/v2 폐기 후 백지에서 재구축. 스택 선택 이유는 [STACK.md](STACK.md),
원고 형식은 [schema/manuscript-schema.md](schema/manuscript-schema.md),
자체 평가는 [SELF-CRITIQUE.md](SELF-CRITIQUE.md).

## 실행

```bash
python3 src/render.py examples/pension-v3/manuscript.json examples/pension-v3
```

의존성: python3 + Pillow. 폰트는 `fonts/`에 벤더링됨.

## 레이아웃 7종

`cover_photo` 풀블리드 사진+하단 헤드라인 · `cover_terminal` 터미널 화면+명령어 ·
`compare` 상단 이미지 밴드+좌우 비교 · `calc` 풀블리드 이미지 배경+계산식/바 ·
`steps` 큰 번호+행마다 실물 슬롯 · `check` 우측 이미지 스트립+체크 행 ·
`cta` 풀블리드 이미지+댓글 키워드 대형

**품질 게이트 (lee 지시): 모든 장면에 주제 대상 이미지 필수.
이미지 없는 장면 = 실패, 타이포 전용 장면 금지.** `image` 없는 슬라이드는
렌더가 거부된다 (steps는 전 행 item 이미지로 대체 가능).

## 예시

- `examples/pension-v3/` — 연금 6장 (손실 프레이밍 커버 → 비교 → 계산 → 순서 → 점검 → CTA)
- `examples/terminal-demo/` — @example-ai 터미널 커버
- `examples/account-popup-demo/` — @example-popup 팝업 사진 커버

사진 자산은 `assets/`에 두고 manuscript의 `image`에 실제 경로를 적는다.
내지 장면은 같은 자산을 장마다 다른 `image_focus`/`image_zoom` 크롭으로 쓴다.

## 생산 (2026-12-19 스프린트)

```bash
python3 src/produce_cards.py   # 카드 5종 -> produced/cards/<slug>/
python3 src/render_reels.py    # 릴스 5종 -> produced/reels/<slug>/ (1080x1920)
python3 src/make_sheets.py     # contact-sheet / before-after / thumb-160
```

기록: [SPRINTS.md](SPRINTS.md), 자체 비판 [SELF-CRITIQUE-2.md](SELF-CRITIQUE-2.md).
