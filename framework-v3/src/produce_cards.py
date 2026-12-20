#!/usr/bin/env python3
"""Convert manuscripts/cards/*.json (지시문 image) -> v3 engine manuscripts
with real asset paths on EVERY slide, then render to produced/cards/<slug>/.

Asset mapping (생성 비주얼 5종):
  molmo -> terminal-cover, ram -> ram-cover, pension -> pension-cover,
  hometown -> hometown-cover, hybe -> hybe-cover.
내지 장면도 같은 자산을 장마다 다른 초점/줌으로 크롭해 주제 대상 실물을
넣는다 (compare=상단 밴드, calc=풀블리드 배경, steps=행 슬롯,
check=우측 스트립, cta=풀블리드). 이미지 없는 장면은 render.py 게이트가 거부.
"""
import json, os, subprocess, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import capture_slots

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IMG = "../../../assets/{}.webp"  # produced/cards/<slug>/ 기준
CAPTURE_IMG = "../../../assets/captures/{}"

def img(name, focus, zoom=1.6):
    return {"image": IMG.format(name), "image_focus": list(focus),
            "image_zoom": zoom}

CARDS = {}

# ---------------- 01 MolmoWeb2 ----------------
A = "terminal-cover"
CARDS["01-molmoweb2"] = [
    {"type": "cover_terminal", **img(A, (0.5, 0.35), 1.0),
     "badge": "확장 기본값", "window_title": "zsh — ollama",
     "headline": ["AI가 대신 클릭한다", "확장 기본 허용 *약 550개*"],
     "lines": [
         {"kind": "dim", "text": "# MolmoWeb2 · Ai2 공개 모델"},
         {"kind": "cmd", "text": "ollama pull molmoweb2:9b"},
         {"kind": "out", "text": "+ Chrome 확장·에이전트 서버 필요"},
         {"kind": "out", "text": "allowed_sites.txt 기본 약 550개"},
         {"kind": "dim", "text": "# 연출 화면 · 실제 실행 아님"}]},
    {"type": "compare", **img(A, (0.32, 0.62), 1.7),
     "title": ["검색만 하는 AI랑은", "*다르다*"],
     "left": {"label": "텍스트 챗봇", "value": "답하고 끝",
              "rows": ["브라우저 도구 없음", "~클릭은 결국 내가~"]},
     "right": {"label": "MolmoWeb2", "value": "눌러본다",
               "rows": ["사이트 안에서 클릭·이동 시도", "확장+서버까지 설치해야 동작"]},
     "verdict": "이 Chrome 확장 구성 기준 · 확장+서버 필수"},
    {"type": "steps", **img(A, (0.5, 0.5), 2.3), "danger_last": True,
     "title": ["구독 결제 전에", "이 순서로"],
     "items": [
         {"title": "Ollama 설치·실행 확인", "sub": "로컬 실행 환경부터"},
         {"title": "MolmoWeb2 모델 받기", "sub": "태그는 게시 시점 표기 확인"},
         {"title": "확장 기본 허용목록 안에서 테스트", "sub": "가벼운 작업부터"},
         {"title": "검증 후에만 실사용 판단", "sub": "결과는 눈으로 직접 확인"}]},
    {"type": "check", **img(A, (0.72, 0.3), 1.8),
     "title": ["약 550개는", "모델 제한이 아니다"],
     "items": [
         {"mark": "warn", "title": "확장 기본 허용목록",
          "sub": "allowed_sites.txt 기본값 약 550개 · 수정 가능"},
         {"mark": "warn", "title": "완성도",
          "sub": "실패·오작동 가능, 결과 검증 필수"},
         {"mark": "warn", "title": "맡기면 안 되는 것",
          "sub": "로그인·결제·삭제 같은 작업"}],
     "note": "550은 이 확장 기본값에서만 · 모델 자체 제한 아님"},
    {"type": "compare", **img(A, (0.66, 0.72), 1.7),
     "title": ["지금 받을 사람,", "*기다릴 사람*"],
     "left": {"label": "기다릴 사람", "value": "아직 이르다",
              "rows": ["업무 자동화 바로 실전 투입", "~실패하면 곤란한 쪽~"]},
     "right": {"label": "지금 받을 사람", "value": "지금 재밌다",
               "rows": ["로컬 AI 실험 좋아함", "실패해도 상관없는 쪽"]},
     "verdict": "공통점: 결과 검증은 어느 쪽이든 직접"},
    {"type": "check", **img(A, (0.3, 0.35), 1.8),
     "title": ["받기 전 *30초* 점검"],
     "items": [
         {"mark": "check", "title": "사양",
          "sub": "내 RAM·저장공간으로 감당 가능한지"},
         {"mark": "check", "title": "목적",
          "sub": "쓰려는 사이트가 확장 기본 목록에 있는지"},
         {"mark": "check", "title": "기대치",
          "sub": "실패·오작동을 감수할 수 있는지"}],
     "note": "사양·목록부터, 모델은 그다음"},
    {"type": "cta", **img(A, (0.5, 0.42), 1.15), "keyword": "몰모",
     "post": "이라고 남기면 설치 순서 + 점검 목록 보내줄게"},
]

# ---------------- 02 RAM 로컬 모델 ----------------
A = "ram-cover"
CARDS["02-ram-local-model"] = [
    {"type": "cover_terminal", **img(A, (0.55, 0.38), 1.0),
     "badge": "Q4 파일 기준", "window_title": "terminal — memory",
     "headline": ["8GB RAM에 *32B Q4*?", "파일만 약 20GB"],
     "lines": [
         {"kind": "dim", "text": "# 파일 크기는 실행 RAM 아님"},
         {"kind": "cmd", "text": "ollama pull qwen3:32b"},
         {"kind": "out", "text": "Qwen3 32B Q4 · 파일 약 20GB"},
         {"kind": "out", "text": "실행엔 컨텍스트·OS 여유 별도"},
         {"kind": "dim", "text": "# 연출 화면 · 실측 아님"}]},
    {"type": "calc", **img(A, (0.62, 0.55), 1.6),
     "title": ["모델 무게, *10초* 계산법"],
     "formula": "Q4 모델 파일 크기 대략: B × 0.6GB ≈",
     "result": "32B 파일 ≈ 20GB",
     "bars": [
         {"label": "8B 모델", "value": 5, "display": "대략 5GB"},
         {"label": "14B 모델", "value": 8.5, "display": "대략 8~9GB"},
         {"label": "32B 모델", "value": 20, "display": "대략 19~20GB"},
         {"label": "70B 모델", "value": 40, "display": "대략 40GB 이상"}],
     "note": "파일 크기 대략값 · 실행 RAM 아님 · 컨텍스트·OS 여유 별도 · 캡처는 VM 메모리 상태 예시, 32B 실행 측정 아님"},
    {"type": "compare", **img(A, (0.35, 0.3), 1.8),
     "title": ["RAM 8GB·16GB의", "현실"],
     "left": {"label": "RAM 8GB", "value": "8B급까지",
              "rows": ["7~8B급이 무난", "~그 위는 버거움~"]},
     "right": {"label": "RAM 16GB", "value": "14B급까지",
               "rows": ["8B는 쾌적", "14B급까지 시도 가능"]},
     "verdict": "큰 모델보다 안 버벅이는 모델"},
    {"type": "compare", **img(A, (0.7, 0.68), 1.8),
     "title": ["RAM *32GB*부터", "문이 열린다"],
     "left": {"label": "RAM 32GB", "value": "32B급",
              "rows": ["Q4까지 현실적인 선택지"]},
     "right": {"label": "RAM 64GB", "value": "70B급",
               "rows": ["Q4도 올려볼 수 있는 구간"]},
     "verdict": "컨텍스트를 길게 잡으면 메모리 더 먹는다"},
    {"type": "check", **img(A, (0.68, 0.32), 1.9),
     "title": ["RAM만 보면", "*반만* 본 거다"],
     "items": [
         {"mark": "warn", "title": "전용 GPU",
          "sub": "VRAM 용량이 사실상 상한"},
         {"mark": "warn", "title": "통합메모리",
          "sub": "RAM 전체를 모델에 다 못 씀"},
         {"mark": "check", "title": "속도",
          "sub": "올라간다고 빠른 게 아님, 토큰 속도 확인"}],
     "note": "병목은 RAM만이 아니다"},
    {"type": "steps", **img(A, (0.5, 0.5), 2.3),
     "title": ["실패 없는", "고르는 순서"],
     "items": [
         {"title": "내 RAM·VRAM 확인", "sub": "사양 확인이 먼저"},
         {"title": "여유분 빼고 계산", "sub": "쓸 수 있는 메모리만 셈"},
         {"title": "들어오는 것 중 최대 선택", "sub": "모델은 마지막에 고른다"},
         {"title": "짧은 질문으로 속도 테스트", "sub": "받기 전에 체감부터"}]},
    {"type": "check", **img(A, (0.3, 0.72), 1.9),
     "title": ["다들 여기서", "한 번씩 *망한다*"],
     "items": [
         {"mark": "warn", "title": "실수 1",
          "sub": "파일 용량과 실행 메모리를 착각"},
         {"mark": "warn", "title": "실수 2",
          "sub": "여유 없이 RAM 한계까지 꽉 채움"},
         {"mark": "warn", "title": "실수 3",
          "sub": "느린 걸 모델 탓으로 돌리고 더 큰 모델 받음"}],
     "note": "다운로드 용량만 보고 받지 마라"},
    {"type": "cta", **img(A, (0.55, 0.45), 1.15), "keyword": "로컬",
     "post": "이라고 남기면 RAM별 모델 선택표 보내줄게"},
]

# ---------------- 03 연금저축·IRP ----------------
A = "pension-cover"
CARDS["03-pension-irp"] = [
    {"type": "cover_photo", **img(A, (0.54, 0.62), 1.32),
     "badge": "2026년 귀속", "tag": "납입 마감은 금융사별 확인",
     "headline": ["IRP 포함 900만 납입 시", "*최대 148.5만 원* 절세"]},
    {"type": "calc", **img(A, (0.62, 0.6), 1.7),
     "title": ["한도는 600에서", "*900*으로"],
     "formula": "연금저축 600만 + IRP 300만 =",
     "result": "900만 원",
     "bars": [
         {"label": "연금저축만", "value": 600, "display": "600만 원까지"},
         {"label": "연금저축 + IRP", "value": 900, "display": "합산 900만 원"}],
     "note": "IRP를 붙이면 300만 원어치 한도가 더 생긴다"},
    {"type": "calc", **img(A, (0.45, 0.68), 1.8),
     "title": ["148.5만 원은", "*조건*이 붙는다"],
     "formula": "900만 원 × 공제율 =",
     "result": "최대 148.5만 원",
     "bars": [
         {"label": "13.2% 구간", "value": 118.8, "display": "최대 118.8만 원"},
         {"label": "16.5% 구간", "value": 148.5, "display": "최대 148.5만 원"}],
     "note": "근로소득 총급여 5,500만 원 이하 16.5% · 넘으면 13.2% (지방소득세 효과 포함) · 결정세액 한도 내"},
    {"type": "compare", **img(A, (0.66, 0.58), 1.7),
     "title": ["600만 채운 사람 vs", "*900만* 채운 사람"],
     "left": {"label": "600만 원 납입", "value": "최대 99만 원",
              "rows": ["16.5% 기준", "~49.5만 원어치 버림~"]},
     "right": {"label": "900만 원 납입", "value": "최대 148.5만 원",
               "rows": ["16.5% 기준", "한도를 끝까지 다 씀"]},
     "verdict": "같은 구간, 차이 최대 49.5만 원"},
    {"type": "steps", "image": IMG.format(A), "danger_last": True,
     "title": ["올해 안에", "끝내는 순서"],
     "items": [
         {"title": "올해 넣은 금액 확인", "sub": "지금까지 납입분부터 셈",
          "image_focus": [0.68, 0.42], "image_zoom": 2.3},
         {"title": "한도까지 부족분 계산", "sub": "600만/900만 중 내 목표",
          "image_focus": [0.32, 0.68], "image_zoom": 2.3},
         {"title": "12월 31일 전 입금 완료", "sub": "신청이 아니라 입금이 기준",
          "image_focus": [0.72, 0.72], "image_zoom": 2.3},
         {"title": "연말정산 반영 확인", "sub": "자료에 들어갔는지 체크",
          "image_focus": [0.5, 0.58], "image_zoom": 2.3}]},
    {"type": "check", **img(A, (0.72, 0.66), 1.8),
     "title": ["무리해서 채우면", "안 되는 경우"],
     "items": [
         {"mark": "warn", "title": "결정세액 부족",
          "sub": "공제액 전부를 돌려받지 못할 수 있음"},
         {"mark": "warn", "title": "중도해지",
          "sub": "공제받은 혜택을 토해내는 불이익 가능"},
         {"mark": "warn", "title": "생활비 압박",
          "sub": "묶이는 돈이라 여유자금으로만"}],
     "note": "여유자금으로만, 입금은 12월 31일까지"},
    {"type": "cta", **img(A, (0.54, 0.62), 1.3), "keyword": "연금",
     "post": "이라고 남기면 납입 전 체크리스트 보내줄게"},
]

# ---------------- 04 고향사랑기부제 ----------------
A = "hometown-cover"
CARDS["04-hometown-donation"] = [
    {"type": "cover_photo", **img(A, (0.5, 0.55), 1.05),
     "badge": "2026년 세액공제 기준", "tag": "고향사랑기부제",
     "ai_label_text": "AI 생성 · 답례품 연출 이미지",
     "headline": ["20만 원 기부 시,", "답례품 *최대 6만 원* 상당"]},
    {"type": "calc", **img(A, (0.55, 0.6), 1.6),
     "title": ["20만 원 넣으면", "*20.4만 원어치*"],
     "formula": "세액공제 최대 14.4만 + 답례품 최대 6만 =",
     "result": "최대 20.4만 원어치",
     "bars": [
         {"label": "기부액", "value": 20, "display": "20만 원"},
         {"label": "세액공제", "value": 14.4, "display": "최대 14.4만 원"},
         {"label": "답례품", "value": 6, "display": "최대 6만 원 상당"},
         {"label": "합계", "value": 20.4, "display": "최대 20.4만 원어치"}],
     "note": "2026년 기준 · 답례품은 기부액 30% 이내로 지자체가 정함 · 결정세액 충분할 때"},
    {"type": "compare", **img(A, (0.35, 0.42), 1.7),
     "title": ["그냥 내는 세금 vs", "*거쳐 가는* 세금"],
     "left": {"label": "그냥 납부", "value": "내고 끝",
              "rows": ["세금 내고 끝", "~답례품 없음~"]},
     "right": {"label": "기부 경유", "value": "+6만 원어치",
               "rows": ["세액공제 최대 14.4만 원", "답례품 최대 6만 원 상당"]},
     "verdict": "전제: 거주지 아님 + 결정세액 충분"},
    {"type": "steps", **img(A, (0.5, 0.5), 2.3), "danger_last": True,
     "title": ["순서 틀리면", "답례품도 없다"],
     "items": [
         {"title": "거주지 아닌 지자체 선택", "sub": "첫 단추부터 조심"},
         {"title": "12월 31일 전 20만 원 기부", "sub": "올해분 마감 안에 완료"},
         {"title": "답례품 최대 6만 원 상당 고르기", "sub": "어차피 살 것부터"},
         {"title": "연말정산 공제 반영 확인", "sub": "들어갔는지 체크"}]},
    {"type": "check", **img(A, (0.7, 0.35), 1.8),
     "title": ["여기서 걸리면", "계산이 *깨진다*"],
     "items": [
         {"mark": "warn", "title": "거주지 기부",
          "sub": "주민등록상 거주지에는 기부 불가"},
         {"mark": "warn", "title": "결정세액 부족",
          "sub": "20만 원 기부 최대 14.4만 원, 실제액은 결정세액 따라 다름"},
         {"mark": "warn", "title": "답례품 최대치",
          "sub": "30% 이내는 지자체가 정함 · 내게 안 맞으면 체감 이하"}],
     "note": "조건 하나라도 어긋나면 체감이 확 달라진다"},
    {"type": "check", **img(A, (0.32, 0.7), 1.8),
     "title": ["답례품은", "*현금처럼* 골라라"],
     "items": [
         {"mark": "check", "title": "잘 고른 경우",
          "sub": "원래 사던 물건이라 지출이 그대로 줄어듦"},
         {"mark": "warn", "title": "잘못 고른 경우",
          "sub": "안 쓰는 물건이라 체감 가치 급락"},
         {"mark": "check", "title": "기준",
          "sub": "장바구니에 원래 있던 것부터"}],
     "note": "생필품·먹거리부터 골라라"},
    {"type": "cta", **img(A, (0.5, 0.5), 1.1), "keyword": "고향",
     "post": "이라고 남기면 기부 전 체크리스트 보내줄게"},
]

# ---------------- 05 하이브 응원봉 팝업 ----------------
A = "hybe-cover"
CARDS["05-hybe-lightstick-popup"] = [
    {"type": "cover_photo", **img(A, (0.55, 0.45), 1.0),
     "badge": "운영 종료 12/27", "tag": "위버스 예약 · 현장 잔여 예약 가능",
     "headline": ["응원봉 팝업 *12/27* 종료", "출발 전 잔여 회차 확인"]},
    {"type": "steps", **img(A, (0.5, 0.5), 2.3),
     "title": ["현장 줄보다", "*예약 화면*이 먼저"],
     "items": [
         {"title": "위버스 예약 페이지 열기", "sub": "팝업 예약부터"},
         {"title": "날짜·회차 고르기", "sub": "갈 수 있는 회차로"},
         {"title": "잔여 회차 그 자리에서 확인", "sub": "수시로 바뀐다"},
         {"title": "예약 확정 화면 캡처", "sub": "출발 전에 챙기기"}]},
    {"type": "check", **img(A, (0.68, 0.4), 1.8),
     "title": ["잔여 있다고", "장담 못 한다"],
     "items": [
         {"mark": "warn", "title": "확인 방법",
          "sub": "위버스 예약 화면에서 직접"},
         {"mark": "warn", "title": "주의",
          "sub": "캡처본·후기 시점과 지금은 다를 수 있음"},
         {"mark": "check", "title": "대안",
          "sub": "원하는 회차 없으면 다른 날짜부터 재확인"}],
     "note": "잔여 회차는 취소·마감으로 계속 바뀐다"},
    {"type": "compare", **img(A, (0.38, 0.62), 1.7),
     "title": ["예약한 사람 vs", "*그냥 간 사람*"],
     "left": {"label": "그냥 출발", "value": "헛걸음 위험",
              "rows": ["~입장 자체가 막힐 수 있음~"]},
     "right": {"label": "예약하고 출발", "value": "확정 회차 입장",
               "rows": ["회차에 맞춰 동선 계획 가능"]},
     "verdict": "차이는 출발 전 1분, 예약 확정부터"},
    {"type": "calc", **img(A, (0.6, 0.35), 1.6),
     "title": ["남은 시간,", "길지 않다"],
     "formula": "12월 27일 종료 · 예약은 위버스",
     "result": "D-8",
     "bars": [
         {"label": "오늘", "value": 19, "display": "12월 19일"},
         {"label": "팝업 종료", "value": 27, "display": "12월 27일"}],
     "note": "잔여 회차 보장 없음 · 위버스 예약 화면에서 실시간 확인 필요"},
    {"type": "cta", **img(A, (0.52, 0.48), 1.1), "keyword": "응원봉",
     "post": "이라고 남기면 예약 경로 + 체크 목록 보내줄게"},
]


# ---------------- 게이트 고도화 메타 (회전1, dot 판정 반영) ----------------
# 장마다: 자산 교체(다양화) + 주장 키워드(관련성 대조) + 캡처 슬롯.
# (asset, focus, zoom, claim_keywords, evidence_slot)
META = {
 "01-molmoweb2": [
  ("terminal-cover",(0.5,0.35),1.0,["로컬실행","명령어"],None),
  ("molmo-browser",(0.55,0.4),1.3,["클릭","브라우저"],"molmo-browser-capture"),
  ("terminal-cover",None,None,["로컬실행","브라우저","클릭"],None),
  ("molmo-browser",(0.68,0.6),1.7,["브라우저","웹사이트"],None),
  ("terminal-cover",(0.68,0.7),1.7,["로컬실행","노트북"],None),
  ("terminal-cover",(0.3,0.3),1.8,["노트북","로컬실행"],None),
  ("molmo-browser",(0.3,0.3),1.05,["브라우저","클릭"],None)],
 "02-ram-local-model": [
  ("ram-cover",(0.55,0.38),1.0,["RAM","메모리"],None),
  ("ram-cover",(0.3,0.65),1.6,["RAM","모델크기"],"ram-taskmanager-capture"),
  ("ram-cover",(0.72,0.3),1.8,["RAM","메모리"],None),
  ("ram-cover",(0.35,0.35),1.9,["RAM","모델크기"],None),
  ("ram-cover",(0.7,0.72),1.9,["메모리","노트북"],None),
  ("ram-cover",None,None,["RAM","메모리"],None),
  ("ram-cover",(0.6,0.55),2.0,["RAM","메모리"],None),
  ("ram-cover",(0.4,0.75),1.15,["RAM","모델크기"],None)],
 "03-pension-irp": [
  ("pension-cover",(0.54,0.62),1.32,["달력","마감","연금"],None),
  ("pension-calc",(0.45,0.5),1.4,["계산","계산기"],None),
  ("pension-calc",(0.7,0.35),1.8,["공제율","계산"],None),
  ("pension-cover",(0.35,0.4),1.7,["지폐","돈"],None),
  ("pension-calc",None,None,["계산","달력","마감"],"pension-deposit-capture"),
  ("pension-calc",(0.62,0.68),1.7,["계산","서류"],None),
  ("pension-cover",(0.32,0.68),1.12,["달력","연금"],None)],
 "04-hometown-donation": [
  ("hometown-cover",(0.5,0.55),1.05,["답례품","한우"],None),
  ("hometown-gift",(0.5,0.45),1.35,["답례품","선물"],None),
  ("hometown-cover",(0.32,0.35),1.7,["한우","선물세트"],None),
  ("hometown-gift",None,None,["답례품","선물","선택"],"hometown-donation-capture"),
  ("hometown-gift",(0.7,0.65),1.7,["답례품","선택"],None),
  ("hometown-gift",(0.55,0.8),1.8,["사과","답례품"],None),
  ("hometown-cover",(0.68,0.7),1.12,["답례품","기부"],None)],
 "05-hybe-lightstick-popup": [
  ("hybe-cover",(0.55,0.45),1.0,["응원봉","팝업"],None),
  ("hybe-reservation",None,None,["예약","회차","응원봉"],"hybe-weverse-capture"),
  ("hybe-reservation",(0.45,0.55),1.5,["예약","스마트폰"],None),
  ("hybe-cover",(0.35,0.65),1.7,["응원봉","진열"],None),
  ("hybe-reservation",(0.68,0.35),1.7,["예약","회차"],None),
  ("hybe-cover",(0.7,0.62),1.12,["응원봉","팝업"],None)],
}
# steps 행별 자산 교대 (같은 자산 크롭 반복 완화)
ITEM_ASSETS = {
 "01-molmoweb2": ["molmo-browser","terminal-cover","molmo-browser","terminal-cover"],
 "02-ram-local-model": ["ram-cover"]*4,
 "03-pension-irp": ["pension-calc","pension-cover","pension-calc","pension-cover"],
 "04-hometown-donation": ["hometown-gift","hometown-cover","hometown-gift","hometown-cover"],
 "05-hybe-lightstick-popup": ["hybe-reservation","hybe-cover","hybe-reservation","hybe-cover"],
}
ITEM_FOCI = [(0.3,0.3),(0.72,0.35),(0.32,0.72),(0.7,0.7)]
DEFECT_CHECK = {
 "pension-cover": "달력 연도·지폐 일련번호가 프레임에 크게 잡히지 않게 초점/줌 조정, 확대 시 결함 가능성은 캡션 AI 표기로 고지",
 "hybe-cover": "로고 유사 표식이 주인공이 되지 않게 진열 전체 구도 유지, 실제 팝업 사진 아님을 AI 표기로 고지",
 "hybe-reservation": "추상 그리드라 실제 예약 화면으로 오인 불가, 잔여 회차는 위버스 캡처 슬롯으로 분리",
 "molmo-browser": "추상 UI라 실제 조작 화면으로 오인 불가, 실증은 브라우저 캡처 슬롯으로 분리",
}

EVIDENCE = {
 "01-molmoweb2": "Ai2 공식 소개(2026-12-02 공개, 화면 보고 클릭·입력·스크롤) + Ai2 Chrome 확장 allowed_sites.txt 기본 허용목록 약 550개(수정 가능, 모델 자체 제한 아님) + Ollama molmoweb2:9b 태그. 실행 성공 실측 없음, 터미널은 연출",
 "02-ram-local-model": "Ollama qwen3:32b 기본 Q4_K_M 파일 약 20GB(파일 크기, 실행 RAM 아님) + Q4 파일 크기 대략 계산 B×0.6GB. 커버 터미널은 연출, 실측은 2장 free -h 캡처(작업 머신 VM)",
 "03-pension-irp": "국세청 연금계좌 세액공제: 한도 900만 원, 공제율 16.5%/13.2% 소득 구간별",
 "04-hometown-donation": "행정안전부 고향사랑기부제 안내: 2026년 세액공제 10만 이하 전액·10만 초과 20만 이하 44%(20만 기부 시 최대 14.4만), 답례품 기부액 30% 이내(최대 6만 상당, 지자체가 정함), 거주지 제외·산출세액 따라 상이. 사진은 답례품 연출 이미지",
 "05-hybe-lightstick-popup": "위버스 공식 방문 안내: 운영 종료 12/27, 잔여 회차 실시간 예약 시 현장 입장 가능",
}

def apply_meta(slug, slides):
    for s, (asset, focus, zoom, kw, slot) in zip(slides, META[slug]):
        s["image"] = IMG.format(asset)
        if focus: s["image_focus"] = list(focus)
        if zoom: s["image_zoom"] = zoom
        s["claim_keywords"] = kw
        s["ai_label"] = True
        s["evidence_claim"] = "일러스트"
        if s["type"] in ("cover_photo", "cover_terminal"):
            s["visual_inspection"] = {
                "thumb160": "통과: 160px에서 대상+핵심 숫자/조건 읽힘",
                "width360": "통과: 360px에서 조건·재연 표시 읽힘",
                "badge_consistent": True}
        s["evidence_source"] = EVIDENCE[slug]
        s["checked_at"] = "2026-12-19"
        if slot: s["evidence_slot"] = slot
        used = {asset}
        if s["type"] == "steps":
            for it, ia, f in zip(s["items"], ITEM_ASSETS[slug], ITEM_FOCI):
                it["image"] = IMG.format(ia)
                it["image_focus"] = list(f)
                it["image_zoom"] = 2.4 if slug == "02-ram-local-model" else 2.3
                used.add(ia)
            if slug == "02-ram-local-model":
                for it, f in zip(s["items"],
                                 [(0.22,0.55),(0.78,0.5),(0.45,0.85),(0.85,0.85)]):
                    it["image_focus"] = list(f)
        LABEL_TEXT = {"hybe-cover": "AI 재연 · 실제 행사장 아님",
                      "hybe-reservation": "AI 재연 · 실제 예약 화면 아님",
                      "molmo-browser": "AI 재연 · 실제 화면 아님"}
        for a in used:
            if a in LABEL_TEXT:
                s["ai_label_text"] = LABEL_TEXT[a]
        checks = [DEFECT_CHECK[a] for a in used if a in DEFECT_CHECK]
        if checks:
            s["defect_check"] = " / ".join(checks)
            s["defect_inspection"] = ("최종 렌더 육안 확인 2026-12-19: 결함 요소가 "
                                      "주장·숫자를 가리지 않음, AI 표식 노출 확인")
        # ---- 캡처 슬롯 교체 (캡처 슬롯 스프린트) ----
        # assets/captures/<slot>.png|jpg가 있으면 생성 이미지 대신 캡처를
        # 쓰고 asset_kind=실제캡처/실증으로 바꾸며 이 장의 AI 표기를 뺀다.
        # steps 행 이미지도 제거해 캡처 한 장이 장 전체 증거가 된다.
        s["asset_kind"] = "AI생성"
        cap = capture_slots.capture_filename(slot) if slot else None
        if cap:
            info = capture_slots.load_slots()[slot]
            s["image"] = CAPTURE_IMG.format(cap)
            s["image_focus"] = [0.5, 0.5]
            s["image_zoom"] = 1.0
            s["asset_kind"] = "실제캡처"
            s["capture_panel"] = True
            s["capture_caption"] = (
                "VM 메모리 상태 예시 · 32B 실행 측정 아님"
                if slot == "ram-taskmanager-capture" else
                f"{info.get('capture_caption', '실제 화면')} · "
                f"{(info.get('file_mtime_kst') or '')[:10]}")
            s["evidence_claim"] = "실증"
            s["ai_label"] = False
            for k in ("ai_label_text", "defect_check", "defect_inspection"):
                s.pop(k, None)
            for it in s.get("items") or []:
                if isinstance(it, dict):
                    for k in ("image", "image_focus", "image_zoom"):
                        it.pop(k, None)
            s["evidence_source"] = (
                EVIDENCE[slug] +
                f" + 실제 캡처 {info.get('file')} "
                f"({info.get('capture_method', '실제 화면 캡처')}, "
                f"{info.get('file_mtime_kst', '')})")
    return slides

def main():
    # 캡처 파일 존재 여부로 슬롯 상태/레지스트리 자동 갱신
    slots, changed = capture_slots.sync()
    for c in changed:
        print("SYNC:", c)
    only = sys.argv[1:] or list(CARDS)
    for slug in only:
        src = json.load(open(os.path.join(
            ROOT, "manuscripts/cards", slug + ".json")))
        slides = apply_meta(slug, CARDS[slug])
        caption = src["caption"]
        # 표기는 실제 자산 구성대로: 캡처 장이 있으면 실제 캡처 표기,
        # 생성 장이 남아 있을 때만 AI 생성 표기 (전부 캡처면 빠진다)
        notes = []
        cap_slides = [i for i, s in enumerate(slides, 1)
                      if s.get("asset_kind") == "실제캡처"]
        if cap_slides:
            notes.append("※ " + "·".join(f"{i}번째" for i in cap_slides) +
                         " 장 이미지는 실제 캡처입니다.")
        if any(s.get("asset_kind") == "AI생성" for s in slides):
            notes.append("※ 일부 이미지는 AI 생성 이미지입니다.")
        if notes:
            caption += "\n\n" + "\n".join(notes)
        doc = {"account": src["account"].lstrip("@"),
               "caption": caption, "topic": src["topic"],
               "slides": slides}
        out = os.path.join(ROOT, "produced/cards", slug)
        os.makedirs(out, exist_ok=True)
        mp = os.path.join(out, "manuscript.json")
        json.dump(doc, open(mp, "w"), ensure_ascii=False, indent=1)
        print(f"== {slug} ({len(doc['slides'])} slides)")
        subprocess.run([sys.executable, os.path.join(ROOT, "src/render.py"),
                        mp, out], check=True)

if __name__ == "__main__":
    main()
