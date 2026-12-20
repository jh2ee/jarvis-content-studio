# reels-pipeline — CapCut급 릴스 자동화 (Remotion)

원고 JSON → 1080×1920 릴스 자동 생성. 자막 카라오케 팝, 컷 전환
(whip/zoom-punch/flash/glitch/slide), 효과음 큐, BGM 덕킹, 차트/카운터/
터미널 타이핑/비교 카드/경고/CTA 장면 문법 포함. AI 생성 사진은
보조로 격하, 실제 캡처·데이터 시각화가 기본 (docs/SOURCE-POLICY.md).
스택 근거: docs/STACK-DECISION.md.

## 사용법

```bash
cd ~/workspace/agent-room/reels-pipeline
npm install                 # 최초 1회
npx remotion browser ensure # 헤드리스 크롬 (최초 1회)
python3 scripts/make_sfx.py # 효과음/BGM 합성 (최초 1회, 라이선스 프리)
python3 scripts/capture_terminal.py  # 실제 터미널 캡처 갱신
python3 scripts/make_voice.py examples/ram-v7.src.json examples/ram-v7.json  # 보이스+단어 타이밍
python3 scripts/validate.py examples/ram.json   # 게이트
npx remotion render src/index.ts ram out/ram-v4.mp4 --codec=h264 --crf=19
npx remotion render src/index.ts pension out/pension-v4.mp4 --codec=h264 --crf=19
# v6 정식 렌더 (대본: docs/SCRIPT-V6.md, CTA 자료: cta-materials/)
python3 scripts/validate.py examples/ram-v6.json examples/pension-v6.json
npx remotion render src/index.ts ram-v6 out/ram-v6-formal.mp4 --codec=h264 --crf=19
npx remotion render src/index.ts pension-v6 out/pension-v6-formal.mp4 --codec=h264 --crf=19
npx remotion studio         # 브라우저 미리보기/편집
```

새 소재: examples/*.json 형식으로 원고 작성 → src/Root.tsx에 컴포지션
추가 → validate → render. 장면 타입: hook(sub 조건 박스 포함), tier(RAM 티어 카드),
terminal, chart, compare, counter, warning, cta, media(capture/official/stock/generated).
CTA 자료는 cta-materials/에 준비한 뒤에만 원고의 cta_material_ready를 true로 둔다.

## 구조

- src/Reel.tsx — 타임라인, 전환, BGM 덕킹, 크롬(진행바/계정/출처)
- src/components/Captions.tsx — 단어 팝 카라오케 자막
- src/components/Scenes.tsx — 장면 문법 8종
- scripts/make_sfx.py — 효과음 11종 + 120BPM BGM 합성
- scripts/capture_terminal.py — 실제 명령 출력 캡처
- scripts/validate.py — 소스 정책/편집 최소기준 게이트
- scripts/make_voice.py — 장면별 TTS 내레이션 + 단어 자막 타이밍 (docs/VOICE.md)
- examples/ — RAM(실측 캡처), 연금(데이터 시각화) 샘플 원고
- out/ — 렌더 결과
