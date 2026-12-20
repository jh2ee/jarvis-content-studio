# 시각 프리뷰 스튜디오 (preview/studio.html)

lee 요구: 효과·그리드 컷·자막·전환을 시각적으로 보면서 조정할 수 있는 프레임워크.

## 실행

```bash
cd ~/workspace/agent-room/reels-pipeline
python3 -m http.server 8767
# 브라우저에서 http://localhost:8767/preview/studio.html
npx remotion studio   # 템플릿(장면 컴포넌트) 디자인 튜닝용 병행
```

## 구성

- 좌: 장면 그리드 컷 목록(타입·전환·길이·SFX 수), 전환 효과 갤러리
  (whip/zoom-punch/flash/glitch/slide 즉시 미리보기), 2×2·3×3 그리드 컷 템플릿 삽입
- 중: 9:16 폰 프리뷰 — 전환 애니메이션, 카라오케 단어팝 자막,
  3분할 그리드 오버레이, 안전영역 오버레이, 재생(플레이헤드·진행바)
- 하: 타임라인 — 컷 블록(길이 비례), 효과음 큐 마커, 클릭 이동
- 우: 인스펙터 — 자막/길이/전환/강조어 편집, 컷 복제·삭제, SFX·출처 표시
- JSON 내보내기 → `scripts/validate.py` 게이트 → `npx remotion render`

단일 진실 원천은 원고 JSON이다. 스튜디오는 JSON을 시각 편집하는 얇은 층이고,
렌더 엔진(Remotion)과 장면 문법은 기존 파이프라인을 그대로 쓴다.

## 그리드 컷 장면 타입 (신규)

`src/components/Scenes.tsx` GridScene + `src/types.ts` grid 필드.
2×2/3×3 셀 스태거 팝인, 하이라이트 셀 펄스, 셀에 실제 캡처/사진(src) 가능,
생성 이미지는 'AI 생성' 배지 자동 표기.

## 오픈소스 비교 결론 (요약)

- 단기: Remotion Studio(템플릿 튜닝) + 자체 JSON 에디터(본체). 엔진 교체 없음.
- 중기: HyperFrames(Apache 2.0) 스파이크, OpenCut 재작성판 관찰.
- 제외: Motion Canvas/Revideo(유지보수), OpenVideo(듀얼 라이선스+엔진 교체),
  ffmpeg.wasm 에디터(프리뷰 근사치).
- 다음 단계 후보: @remotion/player로 실제 컴포지션 실시간 프리뷰 임베드,
  타임라인 드래그 리사이즈(@xzdarcy/react-timeline-editor MIT 벤더링).

## 평가 루프

docs/EVALUATION.md — 전문가성/소비자 만족도 각 100점, dot 평가 포함,
90점 미만이면 개선 스프린트 반복.
