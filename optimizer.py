"""Bounded, offline circuit optimization with a fixed full-unitary verifier.

The optimizer is the external MCP client. This module never calls an LLM or QPU.
It evaluates declarative unitary circuits on at most five qubits.
"""
from dataclasses import dataclass, field
import hashlib
import json
import logging
import math
from threading import RLock
from uuid import uuid4

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import Operator

logging.getLogger('qiskit.transpiler').setLevel(logging.WARNING)

MAX_QUBITS = 5
MAX_GATES = 128
MAX_ATTEMPTS = 12
MAX_TASKS = 32
ATOL = 1e-9
OBJECTIVE = ("cx_count", "depth", "gate_count")
# All two-qubit operations must be represented as CX gates so cost is comparable.
ARITY = {name: (1, 0) for name in ("h", "x", "y", "z", "s", "sdg", "t", "tdg")}
ARITY.update({name: (1, 1) for name in ("rx", "ry", "rz")})
ARITY.update({"u": (1, 3), "cx": (2, 0)})


def gate(name, *qubits, params=None):
    value = {"gate": name, "qubits": list(qubits)}
    if params is not None:
        value["params"] = params
    return value


# Fixed, deliberately inefficient teaching circuits. These are not research-scale
# challenges. The original reference cannot be replaced after starting a task.
CHALLENGES = {
    "ghz_redundant": (3, [
        gate("h", 0), gate("x", 2), gate("x", 2),
        gate("cx", 0, 1), gate("cx", 1, 2),
        gate("cx", 0, 2), gate("cx", 0, 2),
    ]),
    "reverse_cx": (2, [
        gate("h", 0), gate("h", 1), gate("cx", 0, 1),
        gate("h", 0), gate("h", 1),
    ]),
    "swap_redundant": (2, [
        gate("cx", 0, 1), gate("cx", 1, 0), gate("cx", 0, 1),
        gate("cx", 1, 0), gate("cx", 1, 0),
    ]),
    "rotation_merge": (1, [
        gate("rz", 0, params=[math.pi / 4]), gate("rz", 0, params=[math.pi / 4]),
        gate("h", 0), gate("h", 0),
    ]),
}


def build_circuit(num_qubits, gates):
    """Validate a bounded gate list; never execute supplied code or QASM."""
    if type(num_qubits) is not int or not 1 <= num_qubits <= MAX_QUBITS:
        raise ValueError(f"num_qubits must be an integer from 1 to {MAX_QUBITS}.")
    if not isinstance(gates, list) or len(gates) > MAX_GATES:
        raise ValueError(f"gates must be a list of at most {MAX_GATES} operations.")
    circuit = QuantumCircuit(num_qubits)
    normalized = []
    for index, item in enumerate(gates):
        prefix = f"Gate {index}: "
        if not isinstance(item, dict) or set(item) - {"gate", "qubits", "params"}:
            raise ValueError(prefix + "expected only gate, qubits and optional params.")
        name = item.get("gate")
        if not isinstance(name, str) or name not in ARITY:
            raise ValueError(prefix + "unsupported gate.")
        nq, np_ = ARITY[name]
        qubits = item.get("qubits")
        if (not isinstance(qubits, list) or len(qubits) != nq
                or any(type(q) is not int or not 0 <= q < num_qubits for q in qubits)
                or len(set(qubits)) != nq):
            raise ValueError(prefix + "invalid or repeated qubit indices.")
        params = item.get("params", [])
        if (not isinstance(params, list) or len(params) != np_
                or any(type(p) not in (int, float) or abs(p) > 100 * math.pi
                       or not math.isfinite(p) for p in params)):
            raise ValueError(prefix + "invalid rotation parameters (radians).")
        values = [float(p) for p in params]
        getattr(circuit, name)(*values, *qubits)
        normalized.append(gate(name, *qubits, params=values if values else None))
    return circuit, normalized


def metrics(circuit):
    return {"cx_count": int(circuit.count_ops().get("cx", 0)),
            "depth": int(circuit.depth()), "gate_count": int(circuit.size())}


def score(values):
    return tuple(values[key] for key in OBJECTIVE)


def verify(reference_matrix, candidate):
    """Compare the entire unitary, up to global phase, not only |0...0> outputs.

    Numerical equivalence at a stated absolute tolerance, not symbolic proof.
    """
    matrix = Operator(candidate).data
    overlap = np.vdot(reference_matrix, matrix)
    # Find the best global phase; use phase 1 if overlap vanishes.
    phase = overlap / abs(overlap) if abs(overlap) > 0 else 1
    residual = float(np.max(np.abs(matrix - phase * reference_matrix)))
    return {"equivalent": bool(residual <= ATOL),
            "max_element_error": residual,
            "process_fidelity": min(1.0, float(abs(overlap / matrix.shape[0]) ** 2)),
            "absolute_tolerance": ATOL}


def reference_hash(num_qubits, gates):
    encoded = json.dumps({"num_qubits": num_qubits, "gates": gates},
                         sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    return hashlib.sha256(encoded).hexdigest()


@dataclass
class Task:
    challenge_id: str
    num_qubits: int
    reference: list
    reference_matrix: np.ndarray
    reference_sha256: str
    original_metrics: dict
    baseline: dict
    best: list
    best_metrics: dict
    attempts: list = field(default_factory=list)


class OptimizationLab:
    def __init__(self):
        self._tasks = {}
        self._lock = RLock()

    def list_challenges(self):
        return {"challenges": [{"id": key, "num_qubits": value[0],
                                "reference_gate_count": len(value[1])}
                               for key, value in CHALLENGES.items()],
                "allowed_gates": {name: {"qubits": arity[0], "parameters": arity[1]}
                                  for name, arity in ARITY.items()},
                "score_order": list(OBJECTIVE), "max_attempts": MAX_ATTEMPTS,
                "max_qubits": MAX_QUBITS, "max_gates": MAX_GATES,
                "note": "Use challenge_id='custom' with num_qubits and a reference gate list."}

    def start(self, challenge_id, num_qubits=None, reference=None):
        with self._lock:
            if len(self._tasks) >= MAX_TASKS:
                return {"error": "This server has reached its session limit; restart to begin new tasks."}
            if challenge_id == "custom":
                if num_qubits is None or reference is None:
                    return {"error": "Custom tasks require num_qubits and reference."}
            elif challenge_id in CHALLENGES:
                if num_qubits is not None or reference is not None:
                    return {"error": "Built-in challenge references cannot be overridden."}
                num_qubits, reference = CHALLENGES[challenge_id]
            else:
                return {"error": "Unknown challenge. List supported challenges first."}
            try:
                circuit, normalized = build_circuit(num_qubits, reference)
            except ValueError as exc:
                return {"error": str(exc)}
            original = Operator(circuit).data
            original.setflags(write=False)
            # Compare to a deterministic conventional Qiskit compiler baseline.
            compiled = transpile(circuit, basis_gates=["u", "cx"],
                                 optimization_level=3, seed_transpiler=42)
            baseline = {"method": "Qiskit level 3, u/cx basis, seed 42",
                        "metrics": metrics(compiled), "verification": verify(original, compiled)}
            original_metrics = metrics(circuit)
            task_id = uuid4().hex
            self._tasks[task_id] = Task(
                challenge_id, num_qubits, normalized, original,
                reference_hash(num_qubits, normalized), original_metrics, baseline,
                normalized, original_metrics)
            return self.state(task_id)

    def evaluate(self, task_id, candidate):
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return {"error": "Unknown optimization task."}
            if len(task.attempts) >= MAX_ATTEMPTS:
                return {"error": "Attempt budget exhausted.", "task_id": task_id}
            record = {"attempt": len(task.attempts) + 1, "updated_best": False}
            try:
                circuit, normalized = build_circuit(task.num_qubits, candidate)
            except ValueError as exc:
                record.update({"accepted": False, "error": str(exc)})
            else:
                record["candidate"] = normalized
                record["verification"] = verify(task.reference_matrix, circuit)
                record["accepted"] = record["verification"]["equivalent"]
                # Wrong circuits get no objective score, even if smaller.
                if record["accepted"]:
                    result = metrics(circuit)
                    record["metrics"] = result
                    record["beats_reference"] = score(result) < score(task.original_metrics)
                    record["beats_qiskit_baseline"] = (
                        task.baseline["verification"]["equivalent"]
                        and score(result) < score(task.baseline["metrics"]))
                    if score(result) < score(task.best_metrics):
                        task.best = normalized
                        task.best_metrics = result
                        record["updated_best"] = True
            task.attempts.append(record)
            return json.loads(json.dumps({"task_id": task_id, "reference_sha256": task.reference_sha256,
                    **record, "remaining_attempts": MAX_ATTEMPTS - len(task.attempts),
                    "best_metrics": task.best_metrics}, allow_nan=False))

    def state(self, task_id):
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return {"error": "Unknown optimization task."}
            # Serialize a copy so callers cannot alter internal state.
            return json.loads(json.dumps({
                "task_id": task_id, "challenge_id": task.challenge_id,
                "num_qubits": task.num_qubits, "reference": task.reference,
                "reference_sha256": task.reference_sha256,
                "reference_metrics": task.original_metrics,
                "score_order": list(OBJECTIVE), "qiskit_baseline": task.baseline,
                "best_candidate": task.best, "best_metrics": task.best_metrics,
                "attempts": task.attempts, "remaining_attempts": MAX_ATTEMPTS - len(task.attempts),
                "verification": "Full unitary up to global phase, absolute tolerance 1e-9.",
                "scope": "Offline logical circuits; no hardware noise or QPU calls.",
            }, allow_nan=False))
