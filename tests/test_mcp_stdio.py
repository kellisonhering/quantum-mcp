"""Exercise the real MCP client/server protocol over a subprocess."""
import asyncio
import json
import os
from pathlib import Path
import sys
import unittest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


class MCPProtocolTests(unittest.TestCase):
    def test_discover_and_call_tools(self):
        async def exercise():
            params = StdioServerParameters(
                command=sys.executable,
                args=[str(Path(__file__).resolve().parents[1] / "server.py")],
                env={**os.environ, "IBM_QUANTUM_TOKEN": "", "IBM_QUANTUM_INSTANCE": ""},
            )
            async with stdio_client(params) as (read, write):
                async with ClientSession(read, write) as session:
                    await session.initialize()
                    tools = await session.list_tools()
                    self.assertEqual({t.name for t in tools.tools},
                                     {"run_circuit", "get_job_status", "get_job_result"})
                    reply = await session.call_tool("run_circuit", {"description": "GHZ", "num_qubits": 3})
                    self.assertFalse(reply.isError)
                    content = json.loads(reply.content[0].text)
                    self.assertEqual(sum(content["counts"].values()), 1024)
                    self.assertEqual(set(content["counts"]), {"000", "111"})
                    for name in ("get_job_status", "get_job_result"):
                        reply = await session.call_tool(name, {"job_id": "demo"})
                        self.assertIn("error", json.loads(reply.content[0].text))
        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
