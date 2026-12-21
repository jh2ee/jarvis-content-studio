import base64
import json
import os
import sys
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

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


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

    def test_ledger_failure_503_retry_recovery_over_http(self):
        # dot PR #14: corrupt ledger over the real Studio HTTP path.
        # Failure is a retryable 503 (never "unknown"/empty), the
        # manuscript and ledger bytes stay untouched, and after
        # recovery the runner retry applies exactly once; receipt
        # lookup and resend then recover without a second edit.
        from studio import remote_runner
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        ledger = tmp / "ledger.json"
        self.enterContext(patch.object(server, "JOB_LEDGER", str(ledger)))
        rev = self.client.request(self.path)["revision"]
        job = {"job_id": "job-ledger-1", "kind": "reel", "name": "draft",
               "revision": rev, "edits": [{"index": 1, "caption": "new"}]}
        inbox, receipts = tmp / "inbox", tmp / "receipts"
        inbox.mkdir()
        (inbox / "job-ledger-1.json").write_text(json.dumps(job))
        ledger.write_text("{broken")
        out = remote_runner.run_once(inbox, receipts, {"reel:draft"},
                                     self.client, now=1000.0)
        self.assertEqual(out[0]["status"], "retrying")
        self.assertFalse((receipts / "job-ledger-1.json").exists())
        self.assertIn('"caption": "old"', self.client.request(self.path)["text"])
        self.assertEqual(ledger.read_text(), "{broken")
        with self.assertRaises(HTTPError) as e:
            self.client.job_result("job-ledger-1")
        self.assertEqual(e.exception.code, 503)
        self.assertEqual(json.loads(e.exception.read())["error_code"],
                         "ledger_unavailable")
        # Recovery: readable ledger, retry after backoff applies once.
        ledger.write_text("{}")
        out = remote_runner.run_once(inbox, receipts, {"reel:draft"},
                                     self.client, now=1010.0)
        self.assertEqual(out[0]["status"], "applied")
        applied_revision = out[0]["applied_revision"]
        self.assertEqual(self.client.job_result("job-ledger-1")["job_status"],
                         "applied")
        self.assertEqual(remote_runner.run_once(
            inbox, receipts, {"reel:draft"}, self.client, now=1020.0), [])
        # Corrupt again after applying: lookup/resend are 503, not
        # unknown, and nothing edits; restoring recovers the receipt.
        saved = ledger.read_text()
        ledger.write_text("{broken again")
        with self.assertRaises(HTTPError) as e:
            self.client.job_result("job-ledger-1")
        self.assertEqual(e.exception.code, 503)
        data = {**job, "job_digest": remote_runner.job_digest(job)}
        with self.assertRaises(HTTPError) as e:
            self.client.request("/api/tools/apply-edits", data)
        self.assertEqual(e.exception.code, 503)
        self.assertEqual(ledger.read_text(), "{broken again")
        ledger.write_text(saved)
        self.assertEqual(self.client.job_result("job-ledger-1")
                         ["applied_revision"], applied_revision)
        resent = self.client.request("/api/tools/apply-edits", data)
        self.assertTrue(resent["recovered"])
        self.assertEqual(resent["revision"], applied_revision)
        text = self.client.request(self.path)["text"]
        self.assertEqual(text.count('"caption": "new"'), 1)

    def test_expired_applied_envelope_ledger_outage_http(self):
        # dot PR #14 (5cc970e): the needed case is an envelope that
        # already applied before expiry, then the ledger breaks.
        # Over the real Studio HTTP path the expired resend must only
        # retry the ledger query (edit calls: 0, no rejection), and
        # after recovery it must receive the existing applied
        # revision receipt, still with 0 edit calls.
        from studio import job_envelope, remote_runner
        tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        ledger = tmp / "ledger.json"
        self.enterContext(patch.object(server, "JOB_LEDGER", str(ledger)))
        key = b"k" * 48
        now = 1_800_000_000
        rev = self.client.request(self.path)["revision"]
        job = {"job_id": "job-expired-1", "kind": "reel", "name": "draft",
               "revision": rev, "edits": [{"index": 1, "caption": "new"}]}
        env = job_envelope.mint_envelope(job, "muse", "lee", key,
                                         now=now, ttl_seconds=60)
        inbox = tmp / "inbox"
        inbox.mkdir()
        (inbox / "job-expired-1.json").write_text(json.dumps(env))

        class CountingClient:
            """Delegates to the real HTTP client, counts edit calls."""
            def __init__(self, inner):
                self.inner, self.edits, self.queries = inner, 0, 0
            def edit_project(self, kind, name, revision, edits,
                             job_id=None, job_digest=None):
                self.edits += 1
                return self.inner.edit_project(
                    kind, name, revision, edits,
                    job_id=job_id, job_digest=job_digest)
            def job_result(self, job_id):
                self.queries += 1
                return self.inner.job_result(job_id)

        client = CountingClient(self.client)
        # Apply while valid; receipt lands in the first receipts dir.
        out = remote_runner.run_once(inbox, tmp / "receipts1",
                                     {"reel:draft"}, client, now=now,
                                     key=key, require_envelope=True)
        self.assertEqual(out[0]["status"], "applied")
        applied_revision = out[0]["applied_revision"]
        self.assertEqual(client.edits, 1)
        saved_ledger = ledger.read_text()

        # Receipt lost, envelope now expired, ledger corrupt: the
        # resend may only retry the query. No edit, no rejection.
        ledger.write_text("{broken")
        client.edits = 0
        out = remote_runner.run_once(inbox, tmp / "receipts2",
                                     {"reel:draft"}, client,
                                     now=now + 3600, key=key,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "retrying")
        self.assertEqual(client.edits, 0)
        self.assertFalse((tmp / "receipts2" / "job-expired-1.json").exists())
        self.assertFalse((tmp / "receipts2" / "rejected"
                          / "job-expired-1.json").exists())
        self.assertEqual(ledger.read_text(), "{broken")

        # Ledger restored: after backoff the query recovers the
        # existing revision receipt, still without any edit call.
        ledger.write_text(saved_ledger)
        out = remote_runner.run_once(inbox, tmp / "receipts2",
                                     {"reel:draft"}, client,
                                     now=now + 7200, key=key,
                                     require_envelope=True)
        self.assertEqual(out[0]["status"], "applied")
        self.assertTrue(out[0]["recovered"])
        self.assertEqual(out[0]["applied_revision"], applied_revision)
        self.assertEqual(client.edits, 0)
        text = self.client.request(self.path)["text"]
        self.assertEqual(text.count('"caption": "new"'), 1)

    def test_import_and_place_generated_image(self):
        buf = BytesIO()
        Image.new("RGB",(8,8)).save(buf,format="PNG")
        asset = self.client.request("/api/tools/import-image", {"data":base64.b64encode(buf.getvalue()).decode()})
        self.assertTrue((self.reels / "public" / asset["src"]).is_file())
        data = {"kind":"reel","name":"draft","revision":self.client.request(self.path)["revision"],
                "edits":[{"index":1,"asset_id":asset["asset_id"],"asset_kind":"generated"}]}
        self.client.request("/api/tools/apply-edits",data)
        self.assertIn('"kind": "generated"', self.client.request(self.path)["text"])

    def test_card_image_preserves_evidence_gate_and_updates_preview_data(self):
        buf = BytesIO()
        Image.new("RGBA",(12,12)).save(buf,format="PNG")
        asset = self.client.import_image(base64.b64encode(buf.getvalue()).decode())
        self.client.create_project("card","deck",{"slides":[{"type":"compare","title":"tip",
            "claim_keywords":["ram"],"visual_inspection":{"thumb160":"통과"}}]})
        read = self.client.read_project("card","deck")
        result = self.client.edit_project("card","deck",read["revision"],[{
            "index":0,"asset_id":asset["asset_id"],"asset_kind":"generated",
            "asset_rights":"user-created","asset_tags":["ram"]}])
        edited = self.client.read_project("card","deck")["document"]
        slide = edited["slides"][0]
        self.assertTrue(slide["ai_label"])
        self.assertNotIn("visual_inspection", slide)
        self.assertNotIn("evidence_source", slide)
        self.assertIn("AI 생성", edited["caption"])
        root = self.cards / "produced/cards/deck"
        self.assertTrue((root / slide["image"]).is_file())
        import importlib.util
        spec = importlib.util.spec_from_file_location("card_gate",Path(__file__).resolve().parents[2] /
                                                     "framework-v3/src/gate.py")
        gate = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(gate)
        self.assertEqual(gate.asset_meta(slide["image"],root)["source"],"ai_generated")
        errors, _ = gate.validate_deck(edited, root)
        self.assertTrue(any("주장-근거" in msg for msg in errors), errors)
        self.assertNotIn("레지스트리에 없음", str(errors))
        slide["evidence_claim"] = "실증"
        errors, _ = gate.validate_deck(edited, root)
        self.assertTrue(any("실증으로 세지 않는다" in msg for msg in errors), errors)

    def test_structural_edits_add_move_duplicate_delete(self):
        rev = self.client.request(self.path)["revision"]
        out = self.client.edit_project("reel", "draft", rev, [
            {"op": "add", "index": 1, "item": {"caption": "inserted", "dur": 2.5}},
            {"op": "duplicate", "index": 1},
            {"op": "move", "from": 3, "to": 1},
            {"op": "delete", "index": 0},
        ])
        doc = self.client.read_project("reel", "draft")["document"]
        self.assertEqual([sc["caption"] for sc in doc["scenes"]],
                         ["old", "inserted", "inserted"])
        self.assertTrue(all(sc["type"] == "studio-note" for sc in doc["scenes"][1:]))
        self.assertNotEqual(rev, out["revision"])

    def test_structural_edits_reject_forgery_and_keep_last_row(self):
        rev = self.client.request(self.path)["revision"]
        for edits in (
            [{"op": "add", "item": {"caption": "x", "voice": "fake.mp3"}}],
            [{"op": "add", "item": {"caption": "x", "media": {"src": "a.png"}}}],
            [{"op": "add", "index": 9, "item": {"caption": "x"}}],
            [{"op": "move", "from": 0, "to": 9}],
            [{"op": "delete", "index": 0}, {"op": "delete", "index": 0}],
            [{"op": "explode", "index": 0}],
        ):
            with self.assertRaises(HTTPError) as e:
                self.client.edit_project("reel", "draft", rev, edits)
            self.assertEqual(e.exception.code, 400, edits)
        doc = self.client.read_project("reel", "draft")["document"]
        self.assertEqual(len(doc["scenes"]), 2)

    def test_duplicate_drops_voice_and_inspection_proof(self):
        from studio import agent_edit
        doc = {"scenes": [{"type": "studio-note", "caption": "a", "voice": "v.mp3",
                           "words": [{"w": "a"}]}]}
        agent_edit.apply_edits(doc, "reel", [{"op": "duplicate", "index": 0}],
                               self.reels, self.cards)
        self.assertNotIn("voice", doc["scenes"][1])
        self.assertNotIn("words", doc["scenes"][1])
        deck = {"slides": [{"type": "check", "headline": ["h"],
                            "visual_inspection": {"thumb160": "통과"}}]}
        agent_edit.apply_edits(deck, "card", [
            {"op": "duplicate", "index": 0},
            {"op": "add", "item": {"headline": "new", "body": "b", "type": "steps"}},
        ], self.reels, self.cards)
        self.assertNotIn("visual_inspection", deck["slides"][1])
        self.assertEqual(deck["slides"][2]["headline"], ["new"])

    def test_added_cards_match_renderer_schema(self):
        # New cards must be editable drafts in the renderer schema, with
        # placeholders instead of invented figures/evidence.
        from studio import agent_edit
        sys.path.insert(0, os.path.join(ROOT, "framework-v3", "src"))
        import render as card_render
        for row_type in ("compare", "calc", "steps", "check"):
            deck = {"account": "ai.tool.zip", "caption": "c", "slides": [
                {"type": "check", "title": ["h"], "items": []}]}
            agent_edit.apply_edits(deck, "card", [
                {"op": "add", "item": {"headline": "새 장", "body": "첫째\n둘째",
                                       "type": row_type}},
            ], self.reels, self.cards)
            slide = deck["slides"][1]
            for field in card_render.REQUIRED[row_type]:
                self.assertIn(field, slide, (row_type, field))
            self.assertEqual(slide["title"], ["새 장"])
            self.assertEqual(slide["evidence_source"], "출처 확인 필요")
            self.assertEqual(slide["checked_at"], "")
            errors, _ = card_render.validate(
                {"account": "ai.tool.zip", "caption": "c",
                 "slides": [slide]}, self.cards)
            self.assertFalse([e for e in errors
                              if "missing required field" in e], errors)
            if row_type in ("steps", "check"):
                self.assertEqual([i["title"] for i in slide["items"]],
                                 ["첫째", "둘째"])
            if row_type == "calc":
                self.assertEqual(slide["result"], "확인 필요")
                self.assertEqual(slide["bars"][0]["display"], "확인 필요")
        # Headline edits keep the renderer title in sync.
        deck = {"slides": [{"type": "steps", "headline": ["old"],
                            "title": ["old"], "items": []}]}
        agent_edit.apply_edits(deck, "card",
                               [{"index": 0, "headline": "new"}],
                               self.reels, self.cards)
        self.assertEqual(deck["slides"][0]["title"], ["new"])
