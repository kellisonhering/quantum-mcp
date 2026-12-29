"""Summarize a recorded logical-circuit benchmark, including every case."""
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
report = json.loads((HERE / "result.json").read_text())
categories = json.loads((HERE / "case_categories.json").read_text())
counts = {"verified":0,"improved_reference":0,"beats_qiskit":0,"ties_qiskit":0,
          "worse_qiskit":0,"invalid_or_missing":0}
totals = {"reference":0,"agent_best":0,"qiskit":0}


def metric_tuple(m):
    return m["cx_count"], m["depth"], m["gate_count"]


for t in report["tasks"]:
    ref, best, baseline = t["reference_metrics"], t["best_metrics"], t["qiskit_baseline"]["metrics"]
    valid = any(a["accepted"] for a in t["attempts"])
    totals["reference"] += ref["gate_count"]
    totals["agent_best"] += best["gate_count"]
    totals["qiskit"] += baseline["gate_count"]
    if valid:
        counts["verified"] += 1
    else:
        counts["invalid_or_missing"] += 1
    if metric_tuple(best) < metric_tuple(ref):
        counts["improved_reference"] += 1
    # Invalid proposals are reported separately; retaining the original circuit
    # on rejection does not imply the agent produced a verified solution.
    if not valid:
        outcome = "invalid/missing"
    elif not t["qiskit_baseline"]["verification"]["equivalent"]:
        outcome = "baseline invalid"
    elif metric_tuple(best) < metric_tuple(baseline):
        counts["beats_qiskit"] += 1
        outcome = "better"
    elif metric_tuple(best) == metric_tuple(baseline):
        counts["ties_qiskit"] += 1
        outcome = "tie"
    else:
        counts["worse_qiskit"] += 1
        outcome = "worse"
    print(t["case_id"], categories[t["case_id"]], metric_tuple(ref),
          metric_tuple(best), metric_tuple(baseline), outcome, sep=" | ")
print(json.dumps({"counts":counts,"gate_totals":totals}, indent=2))
