import sys
import unittest
from unittest.mock import patch
from studio import server
class RouteTest(unittest.TestCase):
    def invoke(self, method, path, available):
        calls = []
        handler = object.__new__(server.H)
        handler.path = path
        handler.mutation = lambda limit: {"example":"demo"}
        handler.send_json = lambda doc, code=200: (code, doc)
        with patch.object(server, "find_spec", return_value=object() if available else None, create=True), patch.object(server, "run_job", side_effect=lambda *a: calls.append(a) or {"queued":True}):
            result = getattr(handler, method)()
        return result, calls

    def test_health_uses_active_python_package(self):
        (_, payload), _ = self.invoke("do_GET", "/api/health", True)
        self.assertTrue(payload["align_available"])
        (_, payload), _ = self.invoke("do_GET", "/api/health", False)
        self.assertFalse(payload["align_available"])

    def test_alignment_uses_current_python(self):
        (code, payload), calls = self.invoke("do_POST", "/api/reels/align", True)
        self.assertEqual(code, 200)
        self.assertEqual(calls[0][1][0], sys.executable)

    def test_missing_is_not_queued(self):
        (code, payload), calls = self.invoke("do_POST", "/api/reels/align", False)
        self.assertEqual(code, 503)
        self.assertIn("--align", payload["error"])
        self.assertEqual(calls, [])

if __name__ == "__main__":
    unittest.main()
