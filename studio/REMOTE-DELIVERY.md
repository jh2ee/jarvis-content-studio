# Phase 1 — Slack→Mac 원격 전달

목표: Slack 스레드에서 승인된 편집 작업이 lee의 Mac Studio에 적용되고,
영수증 revision이 Mac에서 다시 연 원고 revision과 일치함을 실증한다.
로컬 폴더 테스트로 대체하지 않는다.

## 원칙 (dot 보강 기준, 2026-12-21)

- Slack 본문이나 "승인" 문구 자체는 실행 권한이 아니다.
- 권한은 서명된 승인 봉투다: 승인 기록이 요청자·승인자·프로젝트·
  허용 편집(edits digest)·기준 revision·고유 job ID·만료 시각에
  묶이고, HMAC-SHA256 서명으로 봉인된다 (`studio/job_envelope.py`).
- Mac은 인바운드 포트를 열지 않는다. 러너가 아웃바운드로 inbox를
  폴링하고, loopback Studio에만 적용한다. 렌더·게시·셸·임의 경로는
  작업 스키마에서 계속 제외된다.
- 성공 1건만이 아니라 무권한(서명 없음/위조)·만료·중복·오래된
  revision에서 프로젝트가 바뀌지 않음을 함께 확인한다.

## 흐름

1. 요청자(뮤즈뇽)가 job JSON을 만든다: `{job_id, kind, name, revision, edits}`.
2. lee 승인 후 봉투를 발행한다:
   `python3 -m studio.job_envelope mint --job job.json --requester muse --approver lee --key-file <키 파일>`
3. 봉투 JSON을 Slack 스레드에 올린다. 본문이 공개돼도 서명이 권한이라
   복사·수정본은 Mac에서 거부된다.
4. Mac 쪽(dot/lee)이 봉투를 inbox 폴더에 저장한다. 러너 실행:
   `python3 -m studio.remote_runner --inbox <inbox> --receipts <receipts> --allow reel:<name> --key-file <키 파일> --require-envelope --interval 10`
5. 러너가 서명·만료·바인딩·허용 목록·기준 revision을 검증한 뒤에만
   적용하고, 영수증(`applied_revision`, 승인자, 만료)을 남긴다.
6. 영수증을 같은 Slack 스레드로 회신하고, Mac에서 다시 연 원고
   revision과 일치하는지 대조한다.

## 키 관리

- 키는 저장소에 넣지 않는다. 32바이트 이상 랜덤 값을 체크아웃 밖
  0600 파일에 두고 `--key-file` 또는 `STUDIO_JOB_KEY_FILE`로 넘긴다.
- 발행 측과 Mac이 같은 키를 공유해야 한다. 키 생성·전달은 lee가
  통제하는 경로로만 하고, Slack 본문에 키를 올리지 않는다.
- 키가 새면 교체하고, 교체 전 봉투는 만료(최대 7일)로 자연 소멸한다.

## 완료 기준 (실증 체크리스트)

- [ ] Slack 스레드 봉투 → Mac 적용 → 영수증 회신 → 다시 연 revision 일치
- [ ] 서명 없는 job: 거부, 프로젝트 무변경
- [ ] edits를 고친 봉투: 서명 불일치 거부, 프로젝트 무변경
- [ ] 만료된 봉투: 거부, 프로젝트 무변경
- [ ] 같은 봉투 재전송: 재적용 없음(영수증 멱등)
- [ ] 오래된 revision 봉투: 409 종료 실패, 프로젝트 무변경

단위 테스트: `studio/tests/test_job_envelope.py` (위 부정 케이스 포함).
Mac 실증 전까지 Phase 1 완료로 처리하지 않는다.
