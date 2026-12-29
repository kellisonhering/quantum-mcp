"""Interactive two-round noise pilot with independently replayable MCP evaluations."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

HERE = Path(__file__).resolve().parent
MANIFEST = HERE / "scenarios.json"
MAX_ROUNDS = 2


async def run(output, replay=None):
    data = MANIFEST.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    scenarios = json.loads(data)
    if replay and replay["manifest_sha256"] != digest:
        raise ValueError("Scenario manifest changed.")
    report = {"protocol": "Blinded AI-agent proposal relay to actual MCP stdio noise tools",
              "agent": "Independent ChatGPT agent" if replay is None else "Recorded proposal replay",
              "manifest_sha256": digest, "max_rounds": MAX_ROUNDS,
              "baseline_hidden": True, "simulation_only": True, "rounds": [], "tasks": []}
    params = StdioServerParameters(
        command=sys.executable, args=[str(HERE.parent / "server.py")],
        env={**os.environ, "IBM_QUANTUM_TOKEN": "", "IBM_QUANTUM_INSTANCE": ""})
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            async def call(name, args):
                result = await session.call_tool(name, args)
                if result.isError:
                    raise RuntimeError(f"MCP tool {name} failed")
                payload = json.loads(result.content[0].text)
                if "error" in payload:
                    raise RuntimeError(payload["error"])
                return payload

            live = await call("list_noise_scenarios", {})
            if live != scenarios:
                raise ValueError("Live scenario definitions differ from the frozen manifest.")
            tasks = {}
            for sc in scenarios["scenarios"]:
                state = await call("start_noise_optimization", {"scenario_id": sc["id"]})
                tasks[sc["id"]] = state["task_id"]
            print("NOISE_READY " + json.dumps(scenarios), flush=True)

            for round_number in range(1, MAX_ROUNDS + 1):
                if replay is None:
                    line = await asyncio.to_thread(sys.stdin.readline)
                    if not line.strip() or line.strip() == "STOP":
                        break
                    candidates = json.loads(line)
                else:
                    if round_number > len(replay["rounds"]):
                        break
                    candidates = replay["rounds"][round_number-1]["candidates"]
                if not isinstance(candidates, dict) or set(candidates) - set(tasks):
                    raise ValueError("Expected a JSON object keyed by scenario ID.")
                feedback = {}
                for key, candidate in candidates.items():
                    trial = await call("evaluate_noise_candidate", {
                        "task_id": tasks[key], "candidate": candidate})
                    feedback[key] = {k: trial[k] for k in (
                        "accepted","verification","fidelity","metrics","updated_best",
                        "average_fidelity_change","best_fidelity","best_metrics","error")
                                     if k in trial}
                report["rounds"].append({"round":round_number,"candidates":candidates,"feedback":feedback})
                print("NOISE_FEEDBACK " + json.dumps(feedback), flush=True)
            for key, task_id in tasks.items():
                task = await call("get_noise_optimization_state", {"task_id":task_id})
                task.pop("task_id", None)
                report["tasks"].append(task)
    output.write_text(json.dumps(report, indent=2, allow_nan=False)+"\n")
    if replay:
        for old, new in zip(replay["tasks"], report["tasks"], strict=True):
            for key in ("scenario_id","reference_sha256","noise","best_candidate","best_metrics"):
                if old[key] != new[key]:
                    raise RuntimeError(f"Different replay result: {key}")
            for key in ("reference_fidelity","best_fidelity"):
                if abs(old[key]["average_gate_fidelity"] - new[key]["average_gate_fidelity"]) > 1e-9:
                    raise RuntimeError(f"Different replay fidelity: {key}")
            if [a["accepted"] for a in old["attempts"]] != [a["accepted"] for a in new["attempts"]]:
                raise RuntimeError("Replay verification decisions differ.")
        print("Noise replay matches all recorded candidates and scores.")
    print("NOISE_COMPLETE " + str(output), flush=True)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,default=HERE/"noise_result.local.json")
    p.add_argument("--replay",type=Path)
    a = p.parse_args()
    asyncio.run(run(a.output, json.loads(a.replay.read_text()) if a.replay else None))
