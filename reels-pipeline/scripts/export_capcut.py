#!/usr/bin/env python3
"""원고 JSON -> CapCut draft (draft_content.json) exporter.

목표 아키텍처: lee 요구사항 분석 -> 에이전트가 편집 프로젝트를 직접 조작
-> 시각 프리뷰 확인/조정 -> 렌더링. 이 스크립트는 원고 JSON(단일 진실)을
CapCut 데스크톱에서 열어 손으로 다듬을 수 있는 draft로 내보낸다.

사용법:
  pip install pycapcut
  python3 scripts/export_capcut.py examples/ram-v6.json out/capcut/ram-v6
  # 생성된 폴더를 CapCut drafts 폴더로 복사 후 CapCut 재시작해 열기
  # Windows: %LOCALAPPDATA%\\CapCut\\User Data\\Projects\\com.lveditor.draft\\
  # macOS:   ~/Movies/CapCut/User Data/Projects/com.lveditor.draft/

주의: CapCut 최신 버전은 draft를 암호화할 수 있어 템플릿 재읽기는 제한될 수
있고, 생성 draft 열기/내보내기는 CapCut 데스크톱(주로 Windows 검증)에서 한다.
미디어 경로는 draft 폴더 기준 상대 경로로 복사해 함께 둔다.
"""
import json, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEC = 1_000_000
TRANSITION_MAP = {  # 우리 전환 문법 -> CapCut 전환 이름(근사)
    "flash": "Flash", "glitch": "Signal_Glitch_2", "slide": "Corner_Slide",
    "zoom-punch": "Snap_Zoom", "whip": "Whip_Tear",
}

def main(src: str, outdir: str) -> None:
    import pycapcut as cc
    proj = json.loads(Path(src).read_text(encoding="utf-8"))
    out = Path(outdir); (out / "assets").mkdir(parents=True, exist_ok=True)
    script = cc.ScriptFile(1080, 1920, fps=30)
    script.add_track(cc.TrackType.video, "main")
    script.add_track(cc.TrackType.text, "title")
    script.add_track(cc.TrackType.text, "caption")
    script.add_track(cc.TrackType.audio, "sfx")
    script.add_track(cc.TrackType.audio, "bgm")

    def stage(rel: str) -> str:
        p = ROOT / "public" / rel
        if not p.exists(): p = ROOT / rel
        dst = out / "assets" / p.name
        if p.exists() and not dst.exists(): shutil.copy(p, dst)
        return str(dst)

    t = 0.0
    for i, s in enumerate(proj["scenes"]):
        dur = float(s["dur"]); tr = cc.Timerange(int(t * SEC), int(dur * SEC))
        # 장면 본문: 미디어가 있으면 영상/이미지, 없으면 제목 텍스트 카드
        media = s.get("media")
        if media and media.get("src"):
            seg = cc.VideoSegment(stage(media["src"]), tr)
            name = TRANSITION_MAP.get(s.get("transition", ""))
            if name and hasattr(cc.TransitionType, name):
                try: seg.add_transition(getattr(cc.TransitionType, name))
                except Exception: pass
            script.add_segment(seg, "main")
        else:
            title = ""
            if s.get("hook"): title = " ".join(s["hook"]["lines"])
            elif s.get("tier"): title = f"{s['tier']['ram']} → {s['tier']['model']}"
            elif s.get("grid"): title = s["grid"].get("title", "그리드 컷")
            elif s.get("cta"): title = f"댓글에 '{s['cta']['keyword']}'"
            elif s.get("counter"): title = f"{s['counter']['to']}{s['counter']['suffix']}"
            elif s.get("chart"): title = s["chart"]["title"]
            elif s.get("terminal"): title = s["terminal"]["title"]
            elif s.get("warning"): title = s["warning"]["title"]
            elif s.get("compare"): title = s["compare"]["verdict"]
            if title:
                script.add_segment(cc.TextSegment(title, tr), "title")
        # 자막 트랙 (편집 가능 텍스트로 유지)
        script.add_segment(cc.TextSegment(s["caption"], tr), "caption")
        # 효과음 큐
        for cue in s.get("sfx", []):
            p = ROOT / "public" / "sfx" / f"{cue['name']}.wav"
            if p.exists():
                mat = cc.AudioMaterial(stage(f"sfx/{cue['name']}.wav"))
                atr = cc.Timerange(int((t + cue["at"]) * SEC), int(mat.duration))
                script.add_segment(cc.AudioSegment(mat, atr), "sfx")
        t += dur

    if proj.get("bgm"):
        p = ROOT / "public" / proj["bgm"]
        if p.exists():
            mat = cc.AudioMaterial(stage(proj["bgm"]))
            script.add_segment(cc.AudioSegment(mat,
                cc.Timerange(0, min(int(t * SEC), int(mat.duration))), volume=0.25), "bgm")

    script.dump(str(out / "draft_content.json"))
    meta = {"draft_name": out.name, "draft_id": proj.get("id", out.name),
            "tm_duration": int(t * SEC), "source_manuscript": str(src)}
    (out / "draft_meta_info.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"CapCut draft 생성: {out} (컷 {len(proj['scenes'])}개, {t:.1f}s)")
    print("CapCut drafts 폴더로 복사 후 CapCut 재시작해 여세요.")

if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__); sys.exit(1)
    main(sys.argv[1], sys.argv[2])
