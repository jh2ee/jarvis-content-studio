import json
import os
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from studio import server

FAKE = r'''#!/usr/bin/env python3
import json, pathlib, sys
args = sys.argv[1:]
assert args[-1] == '-' and '--sandbox' in args and 'read-only' in args
assert '--ignore-user-config' in args and 'shell_tool' in args
data = json.loads(sys.stdin.read().split('\nINPUT_JSON\n',1)[1])
if data["topic"] == "fail":
    print("raw provider diagnostic", file=sys.stderr)
    sys.exit(1)
rows = [{"heading": "제목", "caption": "직접 확인한 예시입니다.", "voice": "예시입니다.", "visual": "실제 화면 확인", "duration": 3} for _ in data["slots"]]
if data["topic"] == "bad":
    rows = []
doc = {"items": rows, "post_caption": "테스트 캡션"}
pathlib.Path(args[args.index("--output-last-message")+1]).write_text(json.dumps(doc))
'''

class LocalAgentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fake = Path(self.tmp.name, 'codex')
        self.fake.write_text(FAKE)
        self.fake.chmod(0o700)
        self.http = server.ThreadingHTTPServer(('127.0.0.1', 0), server.H)
        self.addCleanup(self.http.server_close)
        thread = threading.Thread(target=self.http.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.http.shutdown)
        self.url = f'http://127.0.0.1:{self.http.server_port}'
        self.patch = patch.dict(os.environ, {'PATH': self.tmp.name + os.pathsep + os.environ['PATH']})
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def post(self, topic, origin=None, kind='reel'):
        request = Request(self.url + '/api/agent/local-draft',
                          data=json.dumps({'kind': kind, 'topic': topic}).encode(),
                          headers={'Origin': origin or self.url, 'Content-Type':'application/json'})
        try:
            result = urlopen(request, timeout=8)
        except HTTPError as e:
            result = e
        with result:
            return result.status, json.load(result)

    def test_reel_produced_by_local_cli_and_unverified(self):
        code, payload = self.post('릴스')
        self.assertEqual(code, 200)
        self.assertEqual(payload['engine'], 'codex-cli')
        scene = payload['doc']['scenes'][0]
        self.assertEqual(scene['caption'], '직접 확인한 예시입니다.')
        self.assertEqual(scene['dur'], 3)
        self.assertEqual(scene['source'], '')
        self.assertFalse(payload['doc']['cta_material_ready'])

    def test_card_keeps_render_structure(self):
        code, payload = self.post('카드뉴스', kind='card')
        self.assertEqual(code, 200)
        slides = payload['doc']['slides']
        self.assertEqual(slides[0]['headline'][0], '*제목*')
        self.assertEqual(payload['doc']['account'], 'account-ai')
        self.assertEqual(slides[1]['verdict'], '직접 확인한 예시입니다.')
        self.assertEqual(slides[0]['image'], '')

    def test_foreign_origin_is_denied(self):
        code, _ = self.post('릴스', origin='https://other.example')
        self.assertEqual(code, 403)

    def test_unsourced_agent_project_is_blocked_before_render(self):
        with tempfile.TemporaryDirectory() as root:
            Path(root, "examples").mkdir()
            scripts = Path(root, "scripts")
            scripts.mkdir()
            real = Path(server.REELS, "scripts", "validate.py")
            (scripts / "validate.py").write_text(real.read_text())
            body = self.post("검증 대상")[1]
            body["doc"]["cta_material_ready"] = True
            def request(route, payload):
                req = Request(self.url + route, data=json.dumps(payload).encode(),
                              headers={"Origin": self.url, "Content-Type":"application/json"})
                try:
                    return urlopen(req, timeout=8)
                except HTTPError as e:
                    return e
            with patch.object(server, "REELS", root):
                with request("/api/projects/new", {"kind":"reel", "name":"fixture", "doc":body["doc"]}) as created:
                    self.assertEqual(created.status, 200)
                with urlopen(self.url + "/editor?project=reel%3Afixture", timeout=8) as editor:
                    self.assertEqual(editor.status, 200)
                with request("/api/reels/render", {"composition":"fixture"}) as outcome:
                    self.assertEqual(outcome.status, 422)
                    self.assertIn("출처", json.load(outcome)["error"])
            self.assertEqual(list(Path(root, "out").glob("*.mp4")), [])

    def test_invalid_output_and_cli_failure_are_explicit(self):
        self.assertEqual(self.post('bad')[0], 502)
        code, result = self.post('fail')
        self.assertEqual(code, 502)
        self.assertNotIn('raw provider diagnostic', str(result))

if __name__ == '__main__':
    unittest.main()
