# 편집 템플릿 라이브러리

검증된 장면·전환·자막·사운드 조합을 재사용 템플릿으로 고정한다.
레지스트리: templates/templates.json / 스캐폴드: scripts/new_reel.py

## 템플릿 10종
| 템플릿 | 장면 | 전환 | 사운드 | 사용 조건 | 성장 지표 |
|---|---|---|---|---|---|
| hook-loss | hook | zoom-punch | boom+error | 손실/실패+숫자, 질문형, 첫 2초 | 3초 잔존, 스킵률 |
| evidence-capture | terminal/media | whip | whoosh+tick+ding | 실측 화면 증명, AI 생성 금지 | 저장률 |
| chart-limit | chart | slide | pop+error | 한도선 대비 비교 | 저장률 |
| compare-vs | compare | glitch | scratch+ding | 혼동 개념 분리 | 공유율 |
| counter-reveal | counter | zoom-punch | riser+boom | 숫자 공개 지연, 조건 병기 | 완주율 |
| warning-check | warning | glitch | scratch+error | 조건 3개 확인 | 저장률 |
| cta-keyword | cta | flash | pop+ding | 댓글 키워드→DM, 자료 준비 후만 | 댓글, 프로필 전환 |
| grid-tier-map | grid | whip | pop×3 | 티어/후보 격자, 셀 실제 캡처 교체·하이라이트 1개 | 저장률 |
| grid-effect-breakdown | breakdown | flash | click+whoosh | 편집 기법 분해: 결과 뷰포트+자동 타임라인+세리프 제목 | 공유율 |
| grid-effect-flash | grid-effect | glitch | shutter+whoosh | crop-flash/flash-release 리듬 전환, 실제 캡처 소스 | 완주율 |

## 시퀀스 (소재 유형별 고정 흐름)
- tool-failure (@example-ai): hook→evidence→chart→compare→counter→cta
- money-deadline (@example-money): hook→chart→compare→counter→warning→cta
- popup-visit (@example-popup): hook→evidence→chart→warning→cta

## 자동화
```bash
python3 scripts/new_reel.py tool-failure 소재.json examples/새소재.json
python3 scripts/validate.py examples/새소재.json
npx remotion render src/index.ts <컴포지션> out/<이름>.mp4
```
소재 원고에는 caption/source/장면 데이터만 넣으면 전환·효과음·길이
기본값이 템플릿에서 채워진다.

## 대본 기준 (성장 연동)
- 첫 2초: 상황+숫자 질문. 설명문 금지, 구어체.
- 장면마다 유지 장치: 숫자 공개 지연, 다음 질문 예고, 실측 증거.
- 과장 금지: 조건(결정세액, 실행 여유)은 같은 장면에 병기.
- CTA는 받을 자료를 구체 명시. 자료 미준비 시 게시 금지.
