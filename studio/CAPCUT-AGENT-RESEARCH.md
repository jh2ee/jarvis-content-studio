# CapCut AI/에이전트 편집 조사와 우리 에디터 설계 반영

조사일: 2026-12-20. lee 정보("CapCut도 에이전트 기반 편집 지원") 확인 결과,
사실이다. 아래는 공개 자료 기준이며 지역·플랜·버전에 따라 가용성이 다르다.

## CapCut이 이미 지원하는 것

| 기능 | 내용 | 비고 |
|---|---|---|
| EditPilot (데스크톱, 2026-09~) | 자연어 프롬프트로 첫 편집본 생성: 트림, 필러·침묵 제거, 장면 재배열, 전환, 자동 자막. 이후 타임라인 수동 다듬기 | AI 크레딧 소모 가능 |
| Agentic Editing (CapCut World 발표) | 아이디어 설명 후 Multitrack Editor·Film Director·Audio Director 등 에이전트 선택해 프로젝트 구축 | 발표/프리뷰 성격, 가용 범위 확인 필요 |
| Auto Cut | 비트 싱크·음성 쉼 감지·텍스트 지시(AI Script Mode)로 자동 컷 | 모바일/데스크톱, 웹 미지원 |
| Instant AI Video / AI 스크립트 | 주제 입력 → AI 대본 생성 → 스톡 매칭·아바타·보이스·자막 자동 조립, "Edit more"로 고급 편집 진입 | 웹 |
| ChatGPT·Codex 플러그인 | 채팅에서 클립 첨부+편집 설명 → 전환·자막·음악 포함 초안 생성, 채팅 프리뷰 후 CapCut에서 열기 | ByteDance 공식 에이전트 표면. 지역·한도 조건 있음 |
| 생성 모델 | Seedance(영상), Seedream(이미지), Seed Audio(음악·효과음·대사), 배경 제거, 자동 자막, 보이스 | 크레딧제 |
| 범용 공개 편집 API | 개발자 포털/범용 공개 편집 API 문서 미확인. 커뮤니티 MCP 서버들은 draft_content.json 역공학·VectCutAPI 경유 | 버전 변경 시 깨질 수 있음 |

출처:
- https://www.capcut.com/resource/ai-automatic-video-editors?enter_from=share&from_page=article_page
- https://www.capcut.com/help/how-to-use-auto-cut
- https://www.instagram.com/reel/DfYfQsVsWL3/
- https://freakyjolly.com/capcut-ai-features-guide/
- https://editlogic.io/capcut-editpilot-ai-first-pass-edit/
- https://voyager.so/blog/capcut-mcp
- https://hokai.io/kr/hub/tools/capcut

## 설계 반영 (한 페이지 에디터)

CapCut의 검증된 흐름을 그대로 가져왔다:
**프롬프트/요구사항 → 에이전트 첫 편집본 → 같은 화면 타임라인에서 수동 다듬기 → 내보내기.**

- 좌측 "에이전트" 패널: 종류(릴스/카드)·계정·주제·요구사항·
  **dot/뮤즈뇽 논의 결과 입력란**·구조 시퀀스 → 초안 생성.
  생성 즉시 같은 페이지 캔버스·타임라인에 올라가고 수동 편집으로 이어진다.
- 수동 편집: 타임라인 블록 드래그 순서 변경, 오른쪽 끝 드래그 길이 조정,
  장면 추가/복제/분할/삭제, 캔버스 자막·헤드라인 드래그 위치,
  레이어/텍스트/미디어/효과/오디오 패널, 프리뷰 재생, 실행 취소.
- 카드뉴스는 페이지 스트립, 릴스는 타임라인이지만 UI 문법은 동일.
- 선택 장면 에이전트 액션: 후크 강화, 길이 줄이기, 전환 추천,
  효과음 큐 추가, 출처 칸 표시 (EditPilot의 부분 재지시 흐름 대응).

## 차별화 지점 (우리 툴이 CapCut과 다른 이유)

1. **계정 성장 시스템**: 템플릿마다 사용 조건·성장 지표(후크 유지율, 저장률,
   댓글 키워드 전환)가 붙고, 성과 측정→한 변수 A/B 루프와 연결된다.
   CapCut은 범용 편집기라 계정별 전략이 없다.
2. **레퍼런스 구조 강제**: 같은 주제 터진 릴스의 대본 구조를 따라가는
   시퀀스(tool-failure, money-deadline 등)가 초안의 뼈대다.
3. **사실·소스 게이트**: 출처 없는 주장, AI 생성 1/3 초과, 훅 장면 생성,
   CTA 자료 미준비, 최대 수치 조건 누락은 검증 게이트가 렌더/게시를 막는다.
   CapCut 생성 기능은 반대로 생성 이미지를 기본값으로 밀어준다 (slop 위험).
4. **dot 검증 루프**: 논의 결과를 입력란으로 받아 초안에 반영하고,
   통과/수정 필요/미확인 판정을 같은 원고에 기록한다.
5. **카드+릴스 통합 원고**: 하나의 JSON 원고 문법으로 카드뉴스와 릴스를
   같은 에디터에서 다루고, Remotion 렌더와 CapCut draft 내보내기 두 경로를 쓴다.
6. **로컬·무크레딧**: 원고와 소스가 로컬에 남고 생성 크레딧이 없다.
   대신 초안 생성은 현재 로컬 규칙 기반(템플릿+규칙+논의 반영)이라
   CapCut EditPilot의 영상 이해(장면 인식·품질 채점) 수준은 아니다.
   실제 녹화 컷 후보 추출(Auto-Editor/PySceneDetect)과 faster-whisper
   자막 정렬이 다음 단계다.

## 한계 (솔직히)

- 에이전트 초안은 LLM이 아니라 템플릿·규칙 기반이라, 주제 문장을
  그대로 후크에 넣는 수준이다. 대본 문장 품질은 수동 편집/논의로 채워야 한다.
- CapCut 플러그인/EditPilot 실기기 동작은 이 환경에서 검증 못 했다.
- 브라우저 실화면 스크린샷은 환경 제약으로 미확인 (API·JS 문법 검증으로 대체).
