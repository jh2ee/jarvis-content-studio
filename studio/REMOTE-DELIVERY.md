# Phase 1 — 승인 봉투 검증 단계 (Slack→Mac 전달의 선행 단계)

이 PR의 범위는 **봉투 검증 단계**입니다. 인증된 전달(transport)과
영수증 회신은 후속 단계로 분리하며, 이 문서의 체크리스트를
전달 완료로 처리하지 않습니다. 병합 보류, 실키 미생성·미공유 상태입니다.

목표(후속 포함): 승인된 편집 작업이 lee의 Mac Studio에 적용되고,
영수증 revision이 Mac에서 다시 연 원고 revision과 일치함을 실증한다.

## 원칙 (dot 보강 기준, 2026-12-21)

- Slack 본문이나 "승인" 문구 자체는 실행 권한이 아니다.
- 권한은 서명된 승인 봉투다: 승인 기록이 요청자·승인자·프로젝트·
  허용 편집(edits digest)·기준 revision·고유 job ID·만료 시각에
  묶이고, HMAC-SHA256 서명으로 봉인된다 (`studio/job_envelope.py`).
- **Slack에 키와 민감한 편집 내용을 올리지 않는다.** 봉투에는 edits
  평문이 들어 있으므로, 민감한 작업의 봉투 본문을 Slack에 게시하지
  않는다. Slack에는 job ID·digest·상태만 남기고, 봉투 전달 경로는
  인증된 후속 단계에서 정한다.
- 승인자 CLI 인자만으로 승인 처리하지 않는다. 발행(mint)은 lee 승인
  결정 기록 파일(`--approval-record`, job ID·프로젝트·기준 revision·
  edits digest·승인 출처 바인딩)을 요구한다.
- Mac은 인바운드 포트를 열지 않는다. 렌더·게시·셸·임의 경로는
  작업 스키마에서 계속 제외된다.

## 거부 기록과 영수증 분리

- 거부(무서명·위조·만료·허용 목록 밖)는 정식 영수증
  (`receipts/<job_id>.json`)을 차지하지 않고
  `receipts/rejected/<job_id>.json`에 따로 기록된다. 따라서 거부 후
  재승인된 같은 job ID의 정상 작업이 적용될 수 있다.
- 만료된 봉투는 절대 적용되지 않는다. 다만 서명이 유효하면
  조회 전용으로 Studio 원장(job ledger)을 확인해, 만료 전에 이미
  적용된 작업이면 정식 영수증만 복구한다.

## 흐름 (검증 단계)

1. 요청자가 job JSON을 만든다: `{job_id, kind, name, revision, edits}`.
2. lee 승인 후 승인 결정 기록 파일을 만들고 봉투를 발행한다:
   `python3 -m studio.job_envelope mint --job job.json --approval-record approval.json --key-file <키 파일>`
3. 러너 실행:
   `python3 -m studio.remote_runner --inbox <inbox> --receipts <receipts> --allow reel:<name> --key-file <키 파일> --require-envelope --interval 10`
4. 러너가 서명·만료·바인딩·허용 목록·기준 revision을 검증한 뒤에만
   적용하고 정식 영수증을 남긴다.

후속 단계(별도 PR): 인증된 봉투 전달 경로, 영수증 회신, Mac 실증.

## 키 관리

- 키는 저장소에 넣지 않는다. `load_key`가 실제로 검사한다: 파일
  권한 0600(group/other 접근 시 거부), 저장소 체크아웃 내부 경로 거부,
  32바이트 이상.
- 발행 측과 Mac이 같은 키를 공유해야 한다. 키 생성·전달은 lee가
  통제하는 경로로만 하고, Slack 본문에 키를 올리지 않는다.
- 실키 생성·공유는 이 단계에서 하지 않는다.

## 완료 기준 (더미 프로젝트 검증)

- [x] 거부 후 정상 봉투: 거부 기록과 분리돼 같은 job ID 적용 가능
- [x] 만료 후 적용 금지, 이미 적용된 경우 조회 전용 영수증 복구
- [x] 서명 없는 job·edits 위조 봉투: 거부, 프로젝트 무변경
- [x] 같은 봉투 재전송: 재적용 없음(영수증 멱등)
- [ ] 오래된 revision 봉투: 409 종료 실패, 프로젝트 무변경 (Mac 실증)
- [ ] 인증된 전달 → Mac 적용 → 영수증 회신 → revision 일치 (후속)

단위 테스트: `studio/tests/test_job_envelope.py`.
