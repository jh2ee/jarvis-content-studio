import base64
from http.server import ThreadingHTTPServer
from io import BytesIO
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request

from PIL import Image
from studio import server
from studio.studioctl import StudioClient


class AgentToolsTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.reels = Path(tmp) / "reels"
        (self.reels / "examples").mkdir(parents=True)
        self.cards = Path(tmp) / "cards"
        self.enterContext(patch.multiple(server, REELS=str(self.reels), CARDS=str(self.cards)))
        self.http = ThreadingHTTPServer(("127.0.0.1", 0), server.H)
        self.addCleanup(self.http.server_close)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.addCleanup(self.http.shutdown)
        self.client = StudioClient(self.http.server_port)
        self.client.request("/api/projects/new", {"kind":"reel","name":"draft","doc":{
            "scenes":[{"type":"hook","dur":3,"caption":"intro","source":"user brief"},
                      {"type":"studio-note","dur":3,"caption":"old","source":"user brief"}]}})
        self.path = "/api/reels/draft/manuscript"

    def test_write_guard(self):
        path = "/api/reels/render"
        req = Request(self.client.origin + path, b"{}", headers={"Content-Type":"application/json"})
        with self.assertRaises(HTTPError) as e:
            self.client.opener.open(req)
        self.assertEqual(e.exception.code, 403)

    def test_edit_requires_current_revision_and_is_atomic(self):
        read = self.client.request(self.path)
        data = {"kind":"reel","name":"draft","revision":read["revision"],
                "edits":[{"index":1,"caption":"new"}]}
        out = self.client.request("/api/tools/apply-edits", data)
        self.assertNotEqual(read["revision"], out["revision"])
        with self.assertRaises(HTTPError) as e:
            self.client.request("/api/tools/apply-edits", data)
        self.assertEqual(e.exception.code,409)
        data.update(revision=out["revision"], edits=[{"index":1,"caption":"bad"},{"index":99,"caption":"bad"}])
        with self.assertRaises(HTTPError) as e:
            self.client.request("/api/tools/apply-edits", data)
        self.assertEqual(e.exception.code,400)
        self.assertIn('"caption": "new"', self.client.request(self.path)["text"])

    def test_import_and_place_generated_image(self):
        buf = BytesIO()
        Image.new("RGB",(8,8)).save(buf,format="PNG")
        asset = self.client.request("/api/tools/import-image", {"data":base64.b64encode(buf.getvalue()).decode()})
        self.assertTrue((self.reels / "public" / asset["src"]).is_file())
        data = {"kind":"reel","name":"draft","revision":self.client.request(self.path)["revision"],
                "edits":[{"index":1,"asset_id":asset["asset_id"],"asset_kind":"generated"}]}
        self.client.request("/api/tools/apply-edits",data)
        self.assertIn('"kind": "generated"', self.client.request(self.path)["text"])
