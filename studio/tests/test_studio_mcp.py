import asyncio
import os
from pathlib import Path
import sys
import unittest

from test_agent_tools import AgentToolsTest

try:
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
except ImportError:
    ClientSession = None


@unittest.skipUnless(ClientSession, "optional MCP SDK not installed")
class StdioTest(unittest.TestCase):
    setUp = AgentToolsTest.setUp

    def test_discover_read_and_edit_via_mcp(self):
        async def run():
            root = Path(__file__).resolve().parents[2]
            params = StdioServerParameters(command=sys.executable,
                args=["-m","studio.studio_mcp","--port",str(self.http.server_port)],
                cwd=str(root), env={"PATH":os.environ.get("PATH","")})
            async with stdio_client(params) as (reader,writer):
                async with ClientSession(reader,writer) as session:
                    await session.initialize()
                    names = {t.name for t in (await session.list_tools()).tools}
                    self.assertTrue({"read_project","edit_project","import_image","render_project"} <= names)
                    found = await session.call_tool("read_project",{"kind":"reel","name":"draft"})
                    self.assertFalse(found.isError, found)
                    revision = found.structuredContent["revision"]
                    changed = await session.call_tool("edit_project",{"kind":"reel","name":"draft",
                        "revision":revision,"edits":[{"index":1,"caption":"changed over MCP"}]})
                    self.assertFalse(changed.isError, changed)
                    again = await session.call_tool("read_project",{"kind":"reel","name":"draft"})
                    self.assertEqual(again.structuredContent["document"]["scenes"][1]["caption"],"changed over MCP")
        asyncio.run(run())

del AgentToolsTest
