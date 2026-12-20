# 보이스 파이프라인 (v7)

원고 JSON에 `voice`와 장면별 `voice_text`를 넣으면 음성 내레이션 +
단어 단위 자막 타이밍이 자동 생성된다.

## 사용법

```bash
# 1) 원고 작성: examples/ram-v7.src.json 형식
#    voice: {id, name, language, speed}
#    scenes[].caption    화면 자막 (숫자 표기 그대로)
#    scenes[].voice_text 발화형 (숫자·약어 풀어쓰기: 20GB -> 이십 기가바이트)
python3 scripts/make_voice.py examples/ram-v7.src.json examples/ram-v7.json
python3 scripts/validate.py examples/ram-v7.json
npx remotion render src/index.ts ram-v7 out/ram-v7.mp4 --codec=h264 --crf=19
```

## 동작 방식

- 장면 = 문장 1개 = TTS 클립 1개. 컷이 문장 경계에 떨어진다.
- 클립 실제 길이를 ffprobe로 측정해 `scene.dur = 0.12(리드) + 음성 + 0.45(테일)`로
  장면 길이를 음성에 맞춘다. 원고의 추정 dur는 덮어써진다.
- 단어 타이밍: 측정된 음성 구간을 자막 단어별 발화 길이 가중치
  (한글 음절, 숫자 자릿수, 라틴 문자)로 배분한다. 균등 분할이 아니다.
  whisper 강제 정렬은 아직 없음 — 가중 배분이 현재 방식이며,
  문장 내부 쉼 위치까지는 맞추지 못한다.
- 보이스가 있으면 BGM은 0.32 -> 0.13으로 낮아지고(덕킹 유지),
  효과음은 0.9 -> 0.45로 낮아져 내레이션 명료도를 지킨다.
- 목소리 치환이 일어나면 스크립트가 실패로 멈춘다 (조용한 대체 금지).

## 계정별 목소리

- @example-ai: C4 Lily (`avocado_v2:Lily`, 속도 110) — 고정 진행자
  에셋 스펙(`~/workspace/goals/100/files/presenter-assets/ASSET-SPEC.md`) 그대로.
  부드럽고 친근한 톤, 진행자 C3와 짝.
- @example-money: Measured Overpass (`avocado_v2:vdc_3756_ko_kr`, 속도 105) —
  한국어 남성, 비즈니스 톤, 중저음. 돈·세금 주제의 신뢰감과
  @example-ai과의 청각적 구분이 목적.

## v7 샘플

- RAM 66.8초 (9장면), 연금 43.3초 (8장면). RAM은 대본 분량 때문에 길다.
  속도 110은 고정 스펙이라 임의로 올리지 않았다.
- 음성은 AI 생성 내레이션이다. 게시 시 캡션에 AI 음성 표기 필요.
