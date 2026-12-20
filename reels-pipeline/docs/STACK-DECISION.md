# 스택 결정 — CapCut급 릴스 자동화 (2026-12-20)

lee 피드백: AI 생성 사진 = slop, 릴스 편집에 효과음·자막·컷편집·트렌드가
없고 단순 확대/이동뿐. CapCut 같은 편집 툴 기능을 프로그래매틱 도구로
자동화하라는 지시.

## 비교

| 기준 | Remotion (React) | MoviePy (Python) | ffmpeg 필터 체인 | CapCut 자체 |
|---|---|---|---|---|
| 자막 애니메이션 (단어 팝/카라오케) | 컴포넌트로 자유 구현, @remotion/captions 단어 타이밍 | 프레임마다 PIL 합성, 느리고 코드 비대 | drawtext/ASS 자막, 단어 팝 사실상 불가 | 내장, 단 수작업 |
| 컷 전환 (whip/flash/glitch/zoom) | CSS transform+spring, @remotion/transitions | 수동 프레임 연산 | xfade 제한적, 블러/왜곡 조합 어려움 | 내장, 수작업 |
| 효과음/BGM 덕킹 | Audio + volume 콜백으로 큐 시트 기반 덕킹 | 오디오 합성 수동 | sidechaincompress 가능하나 큐 관리 번거로움 | 내장, 수작업 |
| 키프레임/스프링 물리 | spring()/interpolate() 내장 | 직접 구현 | zoompan 등 제한 | 내장 |
| 템플릿 재사용/원고 자동화 | props=원고 JSON, 컴포지션 재사용 | 가능하나 UI 코드 길어짐 | 필터 문자열 지옥 | 자동화 API 없음 |
| 렌더 속도 | 헤드리스 크롬 프레임 캡처, 30초 릴스 수 분 | 느림 | 가장 빠름 | 해당 없음 |
| 라이선스 | 개인·3인 이하 무료(상업 포함), 초과 시 유료 | MIT | LGPL/GPL | 무료/유료 혼합 |
| 유지보수 | React 생태계, 버전 관리 용이 | 단순하나 표현력 한계 | 표현력 한계 | 블랙박스 |

## 결정: Remotion + ffmpeg 후처리 + Python 오디오 합성

- **Remotion**: 장면/자막/전환/스티커/차트/터미널 타이핑을 React
  컴포넌트로. 원고 JSON이 props라 소재만 바꾸면 같은 편집 문법 재사용.
  lee는 개인 크리에이터라 무료 라이선스 범위 (3인 이하, 상업 사용 포함).
- **ffmpeg**: 최종 인코딩 검증, loudnorm, 프레임 추출 QA.
- **Python(numpy) 합성 오디오**: 효과음 11종 + 120BPM BGM 루프를 직접
  합성해 저작권 문제 원천 차단. CapCut 라이브러리 음원은 상업 사용
  조건이 복잡하므로 쓰지 않는다.
- 버린 대안: MoviePy(자막 팝·스프링 구현 비용), 순수 ffmpeg(표현력),
  CapCut 수작업(자동화 불가), HyperFrames(Apache-2.0이나 생태계·템플릿
  성숙도에서 Remotion 우위, 라이선스 문제 생기면 재검토).

## CapCut 기능 대응표 (구현됨)

| CapCut | 이 파이프라인 |
|---|---|
| 자동 자막 단어 하이라이트 | KaraokeCaptions: 4단어 청크, 활성 단어 팝+accent 필, 강조어 색상 |
| 전환: Mix/Push/Zoom/Flash | whip(블러+스큐), zoom-punch, flash, glitch, slide |
| 효과음 큐 | 원고 sfx 큐 시트 → 합성 wav 11종 (pop/whoosh/ding/boom/riser/chaching 등) |
| BGM + 덕킹 | 120BPM 합성 루프, 큐 지점마다 volume 콜백 덕킹, 엔드 페이드 |
| 비트 컷 | bpm 필드, 장면 길이를 비트 그리드에 스냅 가능 (0.5초 단위) |
| 스티커/배지 | Badge 스프링 팝 + 회전, VS 배지, 경고 카드 |
| 텍스트 이펙트 | 후크 라인 스프링 팝, 키워드 색 반전, 카운터 롤업 |
| 진행바/계정 칩 | Chrome 레이어 (상단 진행바, 계정, 장면 카운터, 출처 라인) |

미구현/백로그: 음성 트랙 있을 때 whisper 단어 타임스탬프 연동
(컴포넌트는 동일, 타이밍 소스만 교체), 실제 녹화 클립 슬롯(OffthreadVideo),
트렌딩 음원(라이선스 때문에 의도적 제외 — lee가 직접 입히는 단계로 분리).
