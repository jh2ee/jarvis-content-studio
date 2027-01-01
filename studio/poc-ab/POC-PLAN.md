# A/B 15–30초 PoC 착수 계획 (2026-12-31)

상태: 착수. PR #16은 draft 유지, 승인·머지·게시·유료 모델 사용 없음.
기준 입력: `../manifest/fixture-18s.json`(18초) 구조를 그대로 쓰고, 자산만
로컬 생성 더미 MP4/WAV로 교체한 `manifest-poc.json`을 A/B 공통 입력으로 고정한다.

## A/B 정의
- A안: 공식 HyperFrames preview + 현재 Studio 어댑터
- B안: clawnify/OpenCut 실행 검증
- 기준선(baseline): 이 폴더의 FFmpeg 직접 합성. A/B 어느 쪽도 아니며,
  동일 입력·편집 연산·검증표가 실제로 도는지 확인하는 대조군이다.

## 공통 편집 연산 (양쪽 동일하게 수행)
1. 편집 1: s2-top에 scale keyframe(0ms=1.0 → 6000ms=1.05, linear),
   s2-top transition_in을 dissolve 300ms로 변경 → revision 저장
2. 저장→재열기: canonical JSON diff = 0 확인
3. 재편집: c3 자막 마지막 word cue 종료를 18000→17900ms로 조정,
   s3-bottom에 opacity keyframe(0ms=1.0) 추가 → 새 revision 저장
4. 렌더: 1080x1920, 30fps, 18초 MP4 출력
5. 검증: manifest validator(jsonschema+semantic) + 자산 해시 대조 +
   ffprobe(해상도/fps/길이/코덱) + 원본·결과물·로그 해시 기록

## PoC 게이트 (PR #16 잔여 제약 반영)
- QA measurement confidence=0인데 manual_verdict=pass이면 PoC 실패로 처리한다.
- voice track이 있는데 audio.voice_asset_id=null이면 PoC 실패로 처리한다.
- 렌더/게시 경로는 validator 호출과 승인 기록 없이는 진행하지 않는다.
  이 PoC는 approvals 전부 pending, rights unverified 상태로만 렌더하며
  게시 경로는 열지 않는다(fail-closed 유지).

## 비교표 (A/B 각각 기록)
- 입력 manifest 해시, 편집 후 revision 해시, 재열기 canonical diff
- 렌더 소요 시간, 출력 MP4 해시·ffprobe 결과, 실패 로그
- 자막 cue·컷·오디오 타이밍 ms 단위 유지 여부
- 수동 편집 UI에서 같은 연산을 재현할 수 있는지(왕복 무손실)

## 다음 단위
1. A안: HyperFrames preview에 manifest-poc.json 어댑터 연결, 위 연산 수행
2. B안: clawnify/OpenCut 실행 가능 여부와 같은 연산 재현 검증
3. dot 독립 검수: 기준선 산출물·로그 대조 후 A/B 결과 판정
