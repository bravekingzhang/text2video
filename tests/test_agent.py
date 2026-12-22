"""Run with pip install -e '.[agent]' to include the real stdio handshake."""
import importlib.util
import sys
import unittest
from pathlib import Path

from videomd import compile_md, to_markdown, revision


class Roundtrip(unittest.TestCase):
    def test_roundtrip(self):
        for path in Path("examples").glob("*.video.md"):
            film = compile_md(path.read_text(encoding="utf-8"))
            self.assertEqual(compile_md(to_markdown(film)), film)


@unittest.skipUnless(importlib.util.find_spec("mcp"), "optional MCP dependency")
class StdioTests(unittest.IsolatedAsyncioTestCase):
    async def test_agent(self):
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        server = StdioServerParameters(command=sys.executable, args=["-m", "videomd", "mcp"])
        async with stdio_client(server) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                tools = await client.list_tools()
                self.assertEqual(len(tools.tools), 4)
                text = Path("examples/ride.video.md").read_text(encoding="utf-8")
                res = await client.call_tool("video_compile", {"markdown": text})
                base = res.structuredContent["revision"]
                self.assertEqual(base, revision(text))
                edit = {"base": base, "changes": [{"field":"caption","value":"上学了。","id":"bike"}]}
                reply = await client.call_tool("video_patch", {"markdown":text,"edit":edit})
                self.assertFalse(reply.isError)
                self.assertIn("+> 上学了。",reply.structuredContent["diff"])
                self.assertEqual(reply.structuredContent["impact"]["rerender"], ["bike"])
