import unittest
from studio import server, local_agent

class RenderContractTest(unittest.TestCase):
    def test_agent_reel_has_renderer_theme_and_scene_fields(self):
        for sequence in ["tool-failure", "money-deadline", "popup-visit", "substitute-list", "popup-tour"]:
            with self.subTest(sequence=sequence):
                setup = server.agent_draft({"kind": "reel", "topic": "실험", "sequence": sequence})
                rows = [{"heading":"제목","caption":"설명","visual":"화면","voice":"음성","duration":3}
                        for _ in setup["doc"]["scenes"]]
                doc = local_agent.merge_draft(setup, {"items":rows,"post_caption":"캡션"})["doc"]
                self.assertEqual(set(doc["theme"]), {"bg", "accent", "accent2", "danger", "fg"})
                for s in doc["scenes"]:
                    self.assertIn(s["type"], ("hook", "warning", "cta", "studio-note"))
                    self.assertIn(s["type"] if s["type"] != "studio-note" else "hook", s)
                    if s["type"] == "cta":
                        self.assertIn("promise", s["cta"])
                    else:
                        self.assertEqual(s["source"], "")
