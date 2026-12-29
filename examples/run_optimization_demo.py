"""Replay documented, hand-specified candidates over the actual MCP protocol.

No model API, credentials, hardware calls, or autonomous-agent performance claims.
"""
import asyncio
import json
import math
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def g(name, *qubits, params=None):
    value = {"gate": name, "qubits": list(qubits)}
    if params is not None:
        value["params"] = params
    return value


CANDIDATES = {
    "ghz_redundant": [g("h", 0), g("cx", 0, 1), g("cx", 1, 2)],
    "reverse_cx": [g("cx", 1, 0)],
    "swap_redundant": [g("cx", 0, 1), g("cx", 1, 0), g("cx", 0, 1)],
    "rotation_merge": [g("rz", 0, params=[math.pi / 2])],
}


async def main():
    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).resolve().parents[1] / "server.py")],
        env={**os.environ, "IBM_QUANTUM_TOKEN": "", "IBM_QUANTUM_INSTANCE": ""},
    )
    report = {"method": "Scripted candidate replay through real MCP stdio",
              "note": "Teaching cases with known simplifications, not a model benchmark.",
              "tasks": []}
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            async def call(name, arguments):
                reply = await session.call_tool(name, arguments)
                if reply.isError:
                    raise RuntimeError(f"MCP tool {name} failed")
                payload = json.loads(reply.content[0].text)
                if "error" in payload:
                    raise RuntimeError(payload["error"])
                return payload

            for name, candidate in CANDIDATES.items():
                task = await call("start_optimization", {"challenge_id": name})
                task_id = task["task_id"]
                # An impossibly small identity is an invalid improvement for these tasks.
                wrong = await call("evaluate_optimization", {"task_id": task_id, "candidate": []})
                assert not wrong["accepted"] and "metrics" not in wrong
                trial = await call("evaluate_optimization", {"task_id": task_id, "candidate": candidate})
                assert trial["accepted"] and trial["updated_best"]
                final = await call("get_optimization_state", {"task_id": task_id})
                del final["task_id"]  # Ephemeral server-generated ID not needed for replay.
                report["tasks"].append(final)
    print(json.dumps(report, indent=2, allow_nan=False))


if __name__ == "__main__":
    asyncio.run(main())
