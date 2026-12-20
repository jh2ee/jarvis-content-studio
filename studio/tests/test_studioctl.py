import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from studio import server

class StudioToolTest(unittest.TestCase):
    def test_agent_creates_new_project_and_reads_it_in_same_server(self):
        with tempfile.TemporaryDirectory() as root, patch.object(server, "REELS", root):
            Path(root, "examples").mkdir()
            manuscript = Path(root, "draft.json")
            manuscript.write_text(json.dumps({"title": "로컬 에이전트 테스트",
                "scenes": [{"type": "hook", "caption": "첫 장면", "dur": 3}]}))
            with server.ThreadingHTTPServer(("127.0.0.1", 0), server.H) as http:
                threading.Thread(target=http.serve_forever, daemon=True).start()
                def run(*args):
                    return subprocess.run([sys.executable, "-m", "studio.studioctl",
                        "--port", str(http.server_port), *args], capture_output=True, text=True)
                try:
                    create = run("create", "reel", "cli-demo", str(manuscript))
                    self.assertEqual(create.returncode, 0, create.stderr)
                    self.assertIn("/editor?project=reel%3Acli-demo",
                                  json.loads(create.stdout)["editor"])
                    original = run("read", "reel", "cli-demo")
                    self.assertEqual(json.loads(original.stdout)["document"]["scenes"][0]["caption"], "첫 장면")
                    self.assertIn("cli-demo", json.loads(run("list").stdout)["reels"])
                    self.assertNotEqual(run("create", "reel", "cli-demo", str(manuscript)).returncode, 0)
                    self.assertNotEqual(run("read", "reel", "../cli-demo").returncode, 0)
                finally:
                    http.shutdown()
