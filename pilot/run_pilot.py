"""Small interactive MCP evaluator. The external agent receives references only.

Send one JSON object per line mapping case IDs to candidate gate lists. The harness
allows at most two candidates per case then exports a reproducible report. Baseline
scores are withheld in feedback, revealed only after the trial completes.
"""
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
CASES = HERE / "cases.json"
ROUNDS = 2


async def run(output, replay=None, cases_path=CASES, rounds_limit=ROUNDS):
    raw = cases_path.read_bytes()
    cases = json.loads(raw)
    params = StdioServerParameters(
        command=sys.executable, args=[str(HERE.parent / "server.py")],
        env={**os.environ, "IBM_QUANTUM_TOKEN": "", "IBM_QUANTUM_INSTANCE": ""},
    )
    report = {"protocol": "Blinded reference-only AI-agent pilot via human/agent relay to real MCP stdio",
              "agent": "Independent ChatGPT agent (model not independently disclosed)" if replay is None else "Replay of recorded candidate proposals",
              "cases_sha256": hashlib.sha256(raw).hexdigest(),
              "max_rounds": rounds_limit, "baseline_hidden_during_attempts": True,
              "no_hardware": True, "rounds": [], "tasks": []}
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()

            async def call(name, arguments):
                reply = await session.call_tool(name, arguments)
                if reply.isError:
                    raise RuntimeError(f"MCP tool {name} failed")
                return json.loads(reply.content[0].text)

            tasks = {}
            for case in cases:
                state = await call("start_optimization", {
                    "challenge_id": "custom", "num_qubits": case["num_qubits"],
                    "reference": case["reference"]})
                if "error" in state:
                    raise RuntimeError(state["error"])
                tasks[case["id"]] = state["task_id"]
            print("PILOT_READY " + json.dumps({"cases": cases, "attempts_per_case": rounds_limit}), flush=True)

            for round_id in range(1, rounds_limit+1):
                line = (await asyncio.to_thread(sys.stdin.readline) if replay is None
                        else json.dumps(replay[round_id - 1]["submitted_candidates"])
                        if round_id <= len(replay) else "STOP")
                if not line.strip() or line.strip() == "STOP":
                    break
                supplied = json.loads(line)
                if not isinstance(supplied, dict) or set(supplied) - set(tasks):
                    raise ValueError("Expected one JSON object keyed by case ID.")
                round_record = {"round": round_id, "submitted_candidates": supplied, "feedback": {}}
                for case_id, candidate in supplied.items():
                    result = await call("evaluate_optimization", {"task_id": tasks[case_id], "candidate": candidate})
                    # Do not leak baseline comparisons to the agent.
                    feedback = {key: result[key] for key in (
                        "accepted", "verification", "metrics", "updated_best",
                        "best_metrics", "error") if key in result}
                    round_record["feedback"][case_id] = feedback
                report["rounds"].append(round_record)
                print("PILOT_FEEDBACK " + json.dumps(round_record["feedback"]), flush=True)

            for case_id, task_id in tasks.items():
                state = await call("get_optimization_state", {"task_id": task_id})
                state.pop("task_id", None)
                report["tasks"].append({"case_id": case_id, **state})
    destination = output
    destination.write_text(json.dumps(report, indent=2, allow_nan=False) + "\n")
    print("PILOT_COMPLETE " + str(destination), flush=True)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--rounds", type=int, choices=[1,2], default=ROUNDS)
    parser.add_argument("--replay", type=Path,
                        help="Replay the submitted candidates from an existing JSON report.")
    parser.add_argument("--output", type=Path, default=HERE / "pilot_result.local.json",
                        help="Output report path (default: untracked local result).")
    args = parser.parse_args()
    recorded = json.loads(args.replay.read_text()) if args.replay else None
    if recorded and recorded["cases_sha256"] != hashlib.sha256(args.cases.read_bytes()).hexdigest():
        raise ValueError("Case manifest differs from recorded pilot.")
    result = asyncio.run(run(args.output, recorded["rounds"] if recorded else None,
                             args.cases, recorded["max_rounds"] if recorded else args.rounds))
    if recorded:
        for old, new in zip(recorded["tasks"], result["tasks"], strict=True):
            for key in ("case_id", "reference_sha256", "reference_metrics",
                        "best_candidate", "best_metrics"):
                if old[key] != new[key]:
                    raise RuntimeError(f"Replay differs for {old['case_id']}: {key}")
            if (old["qiskit_baseline"]["metrics"] != new["qiskit_baseline"]["metrics"]
                    or [x["accepted"] for x in old["attempts"]] !=
                       [x["accepted"] for x in new["attempts"]]):
                raise RuntimeError(f"Replay differs for {old['case_id']}: verification or baseline")
        print("Replay matched all recorded candidates, scores and verification decisions.")
