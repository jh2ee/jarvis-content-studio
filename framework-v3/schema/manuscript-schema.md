# manuscript 스키마 (framework-v3)

원고 1개 = 캐러셀 1개. 렌더: `python3 src/render.py <manuscript.json> <out_dir>`
출력: `slide-1.png` … `slide-N.png` (1080×1350), `preview.jpg` (컨택트시트),
`caption.txt` (caption 있을 때). 장수는 고정 아님 — 항목 수에 따라 늘린다.

## 공통

```json
{
  "account": "account-finance | account-ai | account-popup",
  "caption": "캡션 전문 (선택)",
  "slides": [ { "type": "...", ... } ]
}
```

- 마크업: 문자열 안에서 `*키워드*` = 색 반전 덩어리, `~취소선~` = 빨간 취소선.
- 이미지 경로는 manuscript 파일 기준 상대경로. 파일이 없으면 렌더 거부
  (플레이스홀더로 조용히 대체하지 않음).
- `image_focus`: `[x, y]` 0~1, 크롭 초점. `image_zoom`: 1.0 초과 시 더 타이트하게
  크롭(자산 결함을 프레임 밖으로 밀 때).

## 레이아웃 7종

### cover_photo — 풀블리드 사진 커버
필수 `headline` (1~2줄, `*키워드*` 정확히 1개, 숫자 포함).
선택 `image`, `image_focus`, `image_zoom`, `badge`(우상단 회전 배지, 예 "D-12"),
`tag`(헤드라인 위 알약 라벨, 20자 이하), `pattern`(이미지 없을 때 채울 패턴 문자열),
`allow_no_number`(숫자 후크 예외를 의도적으로 허용할 때만).
`body` 필드는 금지 — 넣으면 렌더 거부. 이미지 없으면 숫자 패턴+바 실루엣
그래픽 필드로 화면을 채운다(빈 배경 아님).

### cover_terminal — 터미널 화면 커버
필수 `headline`(cover_photo와 같은 규칙), `lines`.
`lines[]`: `{ "kind": "cmd|out|ok|dim", "text": "..." }`
(cmd=프롬프트+하이라이트, ok=체크+액센트, dim=주석).
선택 `image`(뒤 배경 사진, 어둡게 깔림), `window_title`, `badge`, `cursor`(기본 true).
헤드라인은 하단 액센트 배너에 얹힌다.

### compare — 좌우 비교
필수 `title`(줄 배열), `left`, `right`, `verdict`(하단 판정 밴드).
`left/right`: `{ "label": "...", "value": "600만 원", "rows": ["...", "~취소선 행~"] }`
왼쪽은 종이색+취소선+✕, 오른쪽은 다크+액센트+✓, 가운데 VS 원.

### calc — 계산식 + 바 그래프
필수 `title`, `formula`, `result`(대형 숫자), `bars`.
`bars[]`: `{ "label": "...", "value": 148.5, "display": "148만 5천 원" }`
(value는 숫자, 최대값 바가 액센트). 선택 `note`(조건 각주, 2줄 자동 축소),
`pattern`(배경 패턴, 기본 "%").

### steps — 순서
필수 `title`, `items` (2~6개 권장).
`items[]`: `{ "title": "...", "sub": "...", "image": "경로(선택)",
"image_focus": [x,y] }` — 이미지가 있으면 행 오른쪽 344px를 행 높이만큼
풀블리드 크롭, 없으면 고스트 숫자로 채움. 선택 `danger_last`(마지막 번호 빨강).

### check — 체크 항목
필수 `title`, `items`.
`items[]`: `{ "title": "...", "sub": "...", "mark": "check|warn" }`
선택 `note`(하단 액센트 밴드).

### cta — 댓글 키워드
필수 `keyword`(대형 반전 블록), `post`(키워드 아래 안내문).
선택 `pre`(기본 "댓글에"). 저장/공유 알약과 계정 핸들은 자동.

## 검증 게이트 (렌더 거부 조건)

- **이미지 없는 장면 = 실패** (lee 지시): 모든 슬라이드에 `image`(주제 대상
  실물) 필수, 타이포 전용 장면 금지. steps만 전 행 item 이미지로 대체 가능.
  compare=상단 이미지 밴드, calc=풀블리드 배경+오버레이, check=우측 스트립,
  cta=풀블리드 배경으로 자동 배치된다.
- 알 수 없는 `type` / 필수 필드 누락 / 없는 이미지 파일
- 커버에 `body` 존재, 헤드라인 3줄 이상, 키워드 반전 0개 또는 2개 이상
- 커버 헤드라인에 숫자 없음 (`allow_no_number: true` 명시 시에만 허용)
- calc 바 value가 숫자가 아님

## 릴스 원고 (manuscripts/reels/*.json)

`layout`: `split_presenter`(상단 실제 화면 / 하단 진행자 반반 1080×960+1080×960)
또는 `fullbleed`(기존 풀블리드). 장면마다 클립 슬롯 2종을 선언한다.
슬롯이 비면 정지 이미지로 폴백하되 게이트(`src/gate.py: validate_clip_slots`)가
경고로 백로그를 강제한다 — 조용한 대체 금지.

```json
{
  "layout": "split_presenter",
  "presenter": {"id": "C3", "image": "~/workspace/goals/100/files/presenter-assets/presenter-fixed-wide.png",
                "voice": "~/workspace/goals/100/files/presenter-assets/voice-c4.mp3",
                "voice_use": "clip_own_only"},
  "scenes": [{
    "t": "0-3s", "subtitle": "...", "narration": "...",
    "presenter_clip": {
      "path": null,
      "kind": null,
      "audio": "none",
      "lip_sync": "n/a",
      "fallback_image": "~/workspace/goals/100/files/presenter-assets/presenter-fixed-wide.png",
      "fallback_motion": "slow_zoom_pan"
    },
    "screen_clip": {
      "path": null,
      "kind": null,
      "fallback_image": "assets/molmo-browser.webp",
      "fallback_visual": {"type": "terminal|browser|warning|cta", "title": "...", "lines": ["..."]},
      "capture_slot": "molmo-browser-capture",
      "evidence_claim": "일러스트"
    }
  }]
}
```

- `presenter_clip.kind`: `generated_talking`(대사 포함 생성 클립) |
  `motion_still`(모션 스틸). `audio`: `clip_own`(클립 자체 음성 — 유일하게
  립싱크가 맞는 방식) | `none`(무음 자막). 별도 TTS 얹기(`tts_overlay`)는
  게이트 거부 — 입모양과 어긋난다.
- `lip_sync`: `matched`는 `audio=clip_own`일 때만 선언 가능.
  클립이 비면 `n/a` + 무음 자막 + "AI 생성 인물 · 무음 자막" 표기.
- `screen_clip.kind`: `capture` | `screen_recording` | `generated`.
  비면 `fallback_visual`(연출 시각화, "연출 화면 · 실제 캡처 아님" 표기) 또는
  `fallback_image` 켄번스로 폴백하고 실증으로 세지 않는다.
  `kind=capture`인데 `capture_slot`이 비어 있으면 미확인 거부.
- 경로: `~/` 확장 또는 framework-v3 루트 기준 상대경로. 선언한 파일이
  없으면 렌더 거부, 폴백 이미지가 없어도 거부(split 레이아웃).
- 렌더: `python3 src/render_presenter_reel.py <slug>` →
  `produced/reels/<slug>-presenter/reel.mp4` (1080×1920, 무음 AAC).
