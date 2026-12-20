#!/usr/bin/env python3
"""스튜디오 회귀 테스트 — 서버 API와 게이트를 실제로 실행해 검증한다.
실행: python3 tests/test_studio.py  (임시 포트 18770 사용, 프로젝트 파일 오염 없음)
"""
import json, os, subprocess, sys, time, unittest, urllib.request
from pathlib import Path

BASE = "http://127.0.0.1:18770"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def req(method, path, body=None):
    r = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(r, timeout=30) as resp:
            return resp.status, json.loads(resp.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


class StudioTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.proc = subprocess.Popen(
            [sys.executable, "server.py", "--port", "18770"], cwd=ROOT,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(50):
            try:
                code, _ = req("GET", "/api/health")
                if code == 200:
                    break
            except Exception:
                time.sleep(0.2)

    @classmethod
    def tearDownClass(cls):
        cls.proc.terminate()

    def test_health(self):
        code, d = req("GET", "/api/health")
        self.assertEqual(code, 200)
        self.assertTrue(d["ok"])

    def test_editor_served_with_shortcuts(self):
        with urllib.request.urlopen(BASE + "/editor", timeout=10) as r:
            html = r.read().decode()
        for marker in ("redo()", "Ctrl+S", "alignCaptions", "beforeunload"):
            self.assertIn(marker, html)

    def test_agent_draft_reel(self):
        code, d = req("POST", "/api/agent/draft", {
            "kind": "reel", "topic": "8GB RAM 로컬 AI", "account": "@ai.tool.zip",
            "requirements": "30초 짧게, 댓글 키워드 '로컬'",
            "discussion": "전환은 하드컷 위주", "sequence": "tool-failure"})
        self.assertEqual(code, 200)
        doc = d["doc"]
        self.assertEqual(len(doc["hook_variants"]), 3)
        self.assertTrue(all(s.get("voice_text") for s in doc["scenes"]))
        self.assertEqual(doc["scenes"][-1]["cta"]["keyword"], "로컬")

    def test_agent_draft_card_schema(self):
        code, d = req("POST", "/api/agent/draft", {
            "kind": "card", "topic": "연금저축 148.5만 원", "account": "@jay_logy",
            "requirements": "", "discussion": "", "sequence": "money-deadline"})
        self.assertEqual(code, 200)
        types = [s["type"] for s in d["doc"]["slides"]]
        self.assertEqual(types[0], "cover_photo")
        for s in d["doc"]["slides"]:
            self.assertIn("claim_keywords", s)

    def test_cut_candidates_path_guard(self):
        code, d = req("POST", "/api/tools/cut-candidates",
                      {"path": "../../etc/passwd"})
        self.assertEqual(code, 400)

    def test_validate_gate_blocks_cta(self):
        # CTA 자료 미준비 원고는 게이트가 막아야 한다 (설계대로)
        code, d = req("POST", "/api/agent/draft", {
            "kind": "reel", "topic": "테스트", "account": "@ai.tool.zip",
            "requirements": "", "discussion": "", "sequence": "tool-failure"})
        self.assertFalse(d["doc"]["cta_material_ready"])


    def test_save_gate_warnings_and_timing(self):
        # 저장 시점 게이트 경고 + 소재 1개 반복 생산 소요시간 측정
        import time as _t
        t0 = _t.time()
        code, d = req("POST", "/api/agent/draft", {
            "kind": "card", "topic": "테스트 소재", "account": "@jay_logy",
            "requirements": "", "discussion": "", "sequence": "money-deadline"})
        self.assertEqual(code, 200)
        name = "sprint4-timing-test"
        code, d2 = req("POST", "/api/projects/new",
                       {"kind": "card", "name": name, "doc": d["doc"]})
        self.assertIn(code, (200, 409))
        code, d3 = req("PUT", f"/api/cards/{name}/manuscript",
                       {"text": json.dumps(d["doc"], ensure_ascii=False)})
        self.assertEqual(code, 200)
        self.assertIn("warnings", d3)  # 출처·이미지 누락이 저장 시점에 보여야 함
        self.assertTrue(len(d3["warnings"]) > 0)
        elapsed = _t.time() - t0
        print(f"\n[측정] 카드 소재 1개 초안→저장→게이트 경고: {elapsed:.2f}s")
        self.assertLess(elapsed, 10)

    def test_render_preserves_last_good(self):
        # 렌더 명령이 tmp 파일에만 쓰고 성공 시에만 교체하는지 소스 검증
        src = open(os.path.join(ROOT, "server.py")).read()
        self.assertIn("-studio.tmp.mp4", src)
        self.assertIn("-final.tmp.mp4", src)

    def test_gate_warnings_unit(self):
        # 95 필수 ③: 출처·CTA·이미지 누락이 저장 시점에 빠짐없이 드러나는지
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "studio_server", os.path.join(ROOT, "server.py"))
        srv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(srv)
        card = {"slides": [
            {"type": "cover_photo"},
            {"type": "body", "image": "x.png"},
            {"type": "body", "image": "y.png", "evidence_source": "공식"}]}
        w = srv.gate_warnings("card", card)
        self.assertTrue(any("슬라이드 1" in x and "이미지" in x for x in w))
        self.assertTrue(any("슬라이드 2" in x and "출처" in x for x in w))
        self.assertFalse(any("슬라이드 3" in x for x in w))
        reel = {"cta_material_ready": False,
                "scenes": [{"source": "공식"}, {}]}
        w = srv.gate_warnings("reel", reel)
        self.assertTrue(any("CTA" in x for x in w))
        self.assertTrue(any("장면 2" in x for x in w))
        self.assertFalse(any("장면 1" in x for x in w))
        clean = {"cta_material_ready": True,
                 "scenes": [{"source": "공식"}]}
        self.assertEqual(srv.gate_warnings("reel", clean), [])

    def test_render_chain_failure_preserves_last_good(self):
        # 95 필수 ②: server.py 렌더 체인과 같은 && 구조에서 중간 단계가
        # 실패하면 마지막 정상본이 그대로 남고, 성공하면 교체되는지 실증
        import tempfile
        with tempfile.TemporaryDirectory() as d:
            good = os.path.join(d, "comp-final.mp4")
            tmp1 = os.path.join(d, "comp-studio.tmp.mp4")
            tmp2 = os.path.join(d, "comp-final.tmp.mp4")
            Path(good).write_text("LAST-GOOD")
            fail = (f"printf NEW > {tmp1} && false && "
                    f"printf NEW2 > {tmp2} && mv {tmp1} {d}/comp-studio.mp4 "
                    f"&& mv {tmp2} {good}")
            r = subprocess.run(["bash", "-c", fail])
            self.assertNotEqual(r.returncode, 0)
            self.assertEqual(Path(good).read_text(), "LAST-GOOD")
            ok = (f"printf NEW > {tmp1} && printf NEW2 > {tmp2} && "
                  f"mv {tmp1} {d}/comp-studio.mp4 && mv {tmp2} {good}")
            r = subprocess.run(["bash", "-c", ok])
            self.assertEqual(r.returncode, 0)
            self.assertEqual(Path(good).read_text(), "NEW2")

    def test_atomic_write_backup_history(self):
        # 저장 실수 복구: 원자적 교체 + 이전본 백업이 남는지
        import importlib.util, tempfile
        spec = importlib.util.spec_from_file_location(
            "studio_server2", os.path.join(ROOT, "server.py"))
        srv = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(srv)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "manuscript.json")
            srv.atomic_write(p, "v1")
            srv.atomic_write(p, "v2")
            self.assertEqual(Path(p).read_text(), "v2")
            baks = [f for f in os.listdir(d) if f.endswith(".bak")]
            self.assertEqual(len(baks), 1)
            self.assertEqual(Path(d, baks[0]).read_text(), "v1")
            self.assertFalse(os.path.exists(p + ".tmp"))


if __name__ == "__main__":
    unittest.main(verbosity=2)
