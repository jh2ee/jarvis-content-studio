#!/usr/bin/env python3
"""스튜디오 회귀 테스트 — 서버 API와 게이트를 실제로 실행해 검증한다.
실행: python3 tests/test_studio.py  (임시 포트 18770 사용, 프로젝트 파일 오염 없음)
"""
import json, os, subprocess, sys, time, unittest, urllib.request

BASE = "http://127.0.0.1:18770"
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def req(method, path, body=None):
    r = urllib.request.Request(BASE + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json", "Origin": BASE})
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
        cls.proc.wait(timeout=5)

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
            "kind": "reel", "topic": "8GB RAM 로컬 AI", "account": "@example-ai",
            "requirements": "30초 짧게, 댓글 키워드 '로컬'",
            "discussion": "전환은 하드컷 위주", "sequence": "tool-failure"})
        self.assertEqual(code, 200)
        doc = d["doc"]
        self.assertEqual(len(doc["hook_variants"]), 3)
        self.assertTrue(all(s.get("voice_text") for s in doc["scenes"]))
        self.assertEqual(doc["scenes"][-1]["cta"]["keyword"], "로컬")

    def test_agent_draft_card_schema(self):
        code, d = req("POST", "/api/agent/draft", {
            "kind": "card", "topic": "연금저축 148.5만 원", "account": "@example-money",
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
            "kind": "reel", "topic": "테스트", "account": "@example-ai",
            "requirements": "", "discussion": "", "sequence": "tool-failure"})
        self.assertFalse(d["doc"]["cta_material_ready"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
