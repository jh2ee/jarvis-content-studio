# 목표 아키텍처 (lee 확인, 2026-12-20)

> agent가 CapCut 편집이 가능해지고, lee 요구사항을 분석해서 진행되는 형태면
> lee가 요구한 파이프라인·프레임워크·툴로 진화한 형태다.

```
lee 요구사항 (소재/후크/계정/마감)
  -> 에이전트 분석 (레퍼런스 구조, 대본, 장면 문법 선택)
  -> 편집 프로젝트 직접 조작 (원고 JSON = 단일 진실)
       |- Remotion 프로젝트 (자동 렌더 경로)
       |- CapCut draft (scripts/export_capcut.py, 손편집 경로)
       |- OpenCut (관찰: 재작성판 Editor API/MCP 성숙 시)
  -> 시각 프리뷰 확인/조정 (preview/studio.html + Remotion Studio)
  -> 품질 게이트 (validate.py, dot 검증, 평가 루프 90점)
  -> 렌더링 (Remotion render 또는 CapCut export) -> 게시 전 lee 확인
```

## CapCut draft 조작 가능성 (검토 결과)

- 가능. CapCut은 공개 스크립팅 API가 없지만 draft가 JSON
  (`draft_content.json` + `draft_meta_info.json`)이라 직접 생성/조작할 수 있다.
- pyCapCut(오픈소스)이 draft 생성·템플릿 교체·배치 export를 지원하고,
  capcut-mcp 같은 MCP 서버도 이미 존재한다 (에이전트가 draft를 직접 편집).
- 우리 구현: `scripts/export_capcut.py` — 원고 JSON의 컷/자막/SFX 큐/BGM/
  전환 매핑을 CapCut draft로 내보냄. RAM v6로 생성 검증 완료
  (텍스트 18, 오디오 22 세그먼트).
- 제약:
  - 열기/내보내기는 CapCut 데스크톱이 있는 lee 기기에서 해야 한다
    (주로 Windows 검증, macOS는 draft_info.json 변형 존재).
  - 최신 CapCut은 draft 암호화 가능 — 생성은 되지만 템플릿 재읽기 제한.
  - CapCut 9.x는 Timelines/<UUID>/draft_content.json 이중 동기화와
    미디어 등록(draft_materials)이 필요할 수 있어, 실제 기기에서 열어
    검증하는 단계가 남아 있다.
  - 전환/효과 이름은 CapCut 리소스 ID 기반이라 근사 매핑부터 시작.

## OpenCut 평가 (lee 정보 반영)

- MIT 라이선스, CapCut 대체 오픈소스. classic(브라우저 에디터, 멀티트랙/
  자막/키프레임/효과)은 셀프호스팅 가능(docker compose, Next.js+Postgres+Redis),
  로컬 처리·워터마크 없음.
- 단, classic은 아카이브(유지보수 중단)이고 재작성판(Rust 코어, Editor API,
  MCP, 헤드리스)은 아직 개발 중이라 임베드/API 연동은 지금 불가에 가깝다.
- 우리 연동: 지금은 "렌더 MP4 수동 마무리" 용도로만 가능하고 원고 JSON
  문법을 가져올 수 없다. 재작성판 Editor API/MCP가 나오면 에이전트 편집
  표면으로 재평가. 코어로 채택하지 않는다.

## 역할 분담 확정

- 자동 생성·렌더: Remotion 파이프라인 (기존 자산 유지)
- 시각 확인·조정: preview/studio.html (JSON 에디터) + Remotion Studio
- 손편집·CapCut 효과: CapCut draft export
- 평가: 전문가성/소비자 만족도 90점 루프 (docs/EVALUATION.md, dot 평가자)
