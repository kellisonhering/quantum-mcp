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
                                     {"run_circuit", "get_job_status", "get_job_result",
                                      "list_optimization_challenges", "start_optimization",
                                      "evaluate_optimization", "get_optimization_state"})
                    reply = await session.call_tool("run_circuit", {"description": "GHZ", "num_qubits": 3})
                    self.assertFalse(reply.isError)
                    content = json.loads(reply.content[0].text)
                    self.assertEqual(sum(content["counts"].values()), 1024)
                    self.assertEqual(set(content["counts"]), {"000", "111"})
                    started = await session.call_tool("start_optimization", {"challenge_id": "reverse_cx"})
                    self.assertFalse(started.isError)
                    state = json.loads(started.content[0].text)
                    candidate = [{"gate": "cx", "qubits": [1, 0]}]
                    trial = await session.call_tool("evaluate_optimization", {
                        "task_id": state["task_id"], "candidate": candidate})
                    trial_data = json.loads(trial.content[0].text)
                    self.assertTrue(trial_data["accepted"])
                    self.assertTrue(trial_data["updated_best"])
                    invalid = await session.call_tool("evaluate_optimization", {
                        "task_id": state["task_id"], "candidate": []})
                    self.assertFalse(json.loads(invalid.content[0].text)["accepted"])
                    record = await session.call_tool("get_optimization_state", {"task_id": state["task_id"]})
                    self.assertEqual(json.loads(record.content[0].text)["best_candidate"], candidate)
                    for name in ("get_job_status", "get_job_result"):
                        reply = await session.call_tool(name, {"job_id": "demo"})
                        self.assertIn("error", json.loads(reply.content[0].text))
        asyncio.run(exercise())


if __name__ == "__main__":
    unittest.main()
