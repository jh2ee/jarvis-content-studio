# 릴스 제작 플랫폼 설계·manifest 스키마 (rev-0002, 2026-12-31)

상태: 초안. dot 실검수(수정 필요) 및 PR #16 독립 변형 검사 5건 반영본. A/B PoC 비교 전에 단일 manifest를 고정해
양쪽이 같은 입력으로 비교 가능하게 한다. 구현·PoC·머지는 별도 단위다.

## 합의된 방향 (12/27–28)
- 렌더러 중심: HyperFrames (모션그래픽) + 순수 t2v·i2v 장면 병행
- QC: FFmpeg 기반 (음량 -14 LUFS, TP ≤ -1.0 dBTP, 무음 구간, 해상도/코덱 검사)
- 단일 manifest: 장면·자막·음성·에셋을 한 파일로 기술, 렌더러는 manifest만 읽는다
- 포맷: C3/C4 2분할 — 아래 AI 크리에이터(C3), 위 실사/실화면, 목소리 C4 고정
- TTS: 복수 수단 비교 (립싱크 검수 기준 포함, Strata C4 목소리 vs 싱크 우선 미결)
- A안: 공식 HyperFrames preview + 현재 Studio 어댑터 / B안: clawnify/OpenCut 실행 검증
- 판정: 동일 소재 15–30초 PoC 양쪽 제작 후 비교, Mac 편집 왕복·MP4 검증 포함

## manifest 구조 (실제 스키마와 동일)
파일: `manifest.schema.json` (JSON Schema Draft 2020-12), `fixture-18s.json` (18초 동일 입력),
`validate_manifest.py` (교차 조건 semantic validator), `test_validate_manifest.py` (negative test).

- `schema_version`: semver 문자열 (현재 `0.1.0`). 시간 단위는 전부 정수 ms.
- `project`: id/title/account/format(`two_split_creator`|`full_screen`).
  공개 저장소 fixture의 account는 실제 핸들이 아닌 `@example` 더미만 쓴다.
- `canvas`: width 720–2160, height 1280–3840, fps는 유리수(numerator/denominator).
  프레임 환산: `frame = round(ms * fps / 1000)`, 장면 경계는 프레임 정렬 필수
  (validator가 검사). 반올림 방식은 렌더러 공통 규칙으로 고정하고,
  A/B PoC에서 양쪽이 동일 규칙을 쓰는지 확인한다.
- `creator`: character_id(C3)/voice_id(C4)와 presenter·voice·lip_sync_output asset 참조.
  two_split_creator에서는 character_id=C3, voice_id=C4로 고정하고 audio.tts.voice,
  audio.voice_asset_id, 모든 voice track이 같은 C4 음성 자산을 가리켜야 한다.
  voice track은 타임라인 전체를 공백·겹침 없이 덮어야 한다.
  립싱크 산출물은 별도 asset으로 참조하고, 원본 presenter와 혼동하지 않는다.
- `assets[]`: id/kind(video|image|audio|hyperframes|t2v|i2v)/sha256/origin/
  provenance(real_capture|real_footage|ai_generated|illustrative|fixture)/
  rights_status(cleared|unverified|blocked)/duration_ms.
  `fixture://` origin과 합성 checksum은 구조 테스트 전용이며 실제 렌더 검증이 아니다.
  provenance와 origin의 fixture 여부가 어긋나면 오류이고, fixture origin은
  `fixture://<asset id>`로 고정되며, fixture 자산은 rights_status=cleared가 될 수 없고
  publish/asset_rights 승인 상태에 fixture 자산이 있으면 거부한다(실자산·fixture 분리).
  실제 자산 origin은 자산 루트 기준 안전한 상대 경로만 허용한다(절대 경로·`..`·URI·
  `~`·역슬래시 거부). 실제 자산은 `verify_asset_files()`로 파일 바이트 해시를 대조한
  뒤에만 렌더 게이트를 통과하며, 이 검사는 심볼릭 링크 해소 후에도 루트 밖을
  가리키면 거부하고 provenance/origin 불일치를 skip이 아닌 오류로 처리한다.
- `scenes[]`: timeline_start/end_ms(정렬·비중첩·연속, 0에서 시작), tracks[].
  - track: role(top|bottom_creator|full|overlay), asset_id, source_start/end_ms,
    placement(x/y/width/height/z, 캔버스 내부), fit(cover|contain|fill),
    transition_in(cut|dissolve|fade + duration_ms ≤1000), keyframes[].
  - v0.1 source→timeline 매핑은 1:1 (source 길이 = 장면 길이). 속도 램프는 스키마 개정 후.
  - two_split_creator 장면은 top 1개 + bottom_creator 1개가 정확히 있어야 한다.
    bottom_creator는 creator presenter/lip-sync 자산만 참조할 수 있고 top은 그 자산을
    참조할 수 없으며, overlay를 제외한 track placement 사각형끼리 겹칠 수 없고
    top 영역은 bottom_creator 영역 위에서 끝나야 한다.
  - keyframe: at_ms(장면 내부 0..장면길이, 정렬), property는
    opacity|scale|x|y|rotation_deg만 허용, value는 숫자,
    interpolation은 hold|linear|ease_in_out.
- `captions[]`: start/end_ms, style=`S3-karaoke`, words[] word/syllable cue
  (각 cue는 자막 구간 내부, 순서 유지). 자막은 비중첩, 타임라인 이내.
- `audio`: voice/music asset 참조, tracks[](voice|music 타임라인 배치, source/timeline
  길이 일치), tts(provider/voice/script), target_lufs=-14 고정,
  true_peak_dbtp_max ≤ -1.0, music_duck_db 0–30.
- `qc.lip_sync`: pass_max_ms=80, manual_review_max_ms=120 고정
  (80 초과~120 미만 및 낮은 confidence는 수동 판정, 120 이상 재작업).
- `qa_evidence`: report_path, measurements[](clip_id, start/end_ms, eval_fps,
  offset_frames/ms, confidence, manual_verdict, evidence_timecode),
  tool_versions, commands, cost_usd, failure_log_path. 원본/최종 MP4와 연결해 추적한다.
  판정은 측정값과 모순될 수 없다: |offset|≥120ms는 fail, 80<|offset|<120ms는
  manual_review/fail만 허용하고, offset_frames와 offset_ms는 eval_fps 기준으로
  일치해야 하며, pass에는 confidence와 evidence_timecode가 필요하고, 같은
  clip 구간에 측정 기록이 중복될 수 없다. publish=approved는 QA 측정이 있고
  전부 pass이며 report_path·commands·tool_versions가 채워져야 한다.
- `approvals`: asset_rights/ai_label/publish 각각 pending|approved|blocked.
  fail-closed: publish=approved는 asset_rights·ai_label approved이고
  모든 asset rights_status=cleared일 때만 허용 (validator 강제).
  화면 내 AI 라벨 없음(lee 결정)과 게시 단계 AI 레이블·캡션 고지는 별도 게이트다.
- `revision`: id/parent_id/created_at/author. append-only — 이전 revision을 덮어쓰지 않고
  새 revision이 parent를 참조한다. 동시 수정 충돌 시 덮어쓰기 대신 충돌 revision을
  분리해 사람이 병합을 결정한다. undo/redo는 파일 덮어쓰기가 아니라 revision 포인터
  이동으로 정의한다 (redo 대상 revision이 남아 있는 동안만 가능).

## 검증 (왕복 무손실 포함)
1. `python3 validate_manifest.py fixture-18s.json` — JSON Schema + semantic 검사.
   `jsonschema` 미설치 시 검사를 건너뛰지 않고 실패로 종료한다(fail-closed).
2. `python3 -m unittest test_validate_manifest -v` — dot 지적 오류 11건+word cue와
   PR #16 변형 검사 5건(C3/C4 참조·음성 공백, 영역 중첩, fixture 권리 승인 우회,
   QA 판정 모순, 자산 경로 루트 탈출·fixture 구분 우회)을 포함한 negative test가
   전부 거부되는지 확인.
3. 왕복: UI 편집→manifest→에이전트 수정→UI 재편집→렌더에서 자막 cue·컷·오디오
   타이밍이 ms 단위로 유지되고, 저장 후 재열기 canonical diff=0,
   동일 manifest 재렌더 재현을 A/B PoC 합격 조건으로 둔다 (아직 미실행).

## 미결
1. 프레임 반올림 규칙의 렌더러 간 동일 적용 확인 (A/B PoC에서 검증)
2. PoC 소재 선정과 검수표, TTS/t2v/i2v 후보 비용·라이선스, C4 복제 권한
3. PR 등록: lee 승인대로 dot이 draft PR 등록 담당, 작성자/검수자 분리, 머지는 교차 리뷰 후
