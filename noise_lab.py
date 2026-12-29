"""Bounded offline noise-aware optimization using synthetic local channels.

For up to three system qubits, simulate a normalized Choi state: entangle each
system qubit with a noiseless reference qubit, apply the candidate and a
depolarizing channel after each gate. Its overlap with the ideal Choi state
gives process fidelity; the usual dimension-dependent formula gives average
gate fidelity. This is deterministic and is not IBM hardware calibration.
"""
from dataclasses import dataclass, field
from functools import lru_cache
from itertools import product
import json
import math
from threading import RLock
from uuid import uuid4

import numpy as np
from qiskit import QuantumCircuit, transpile
from qiskit.quantum_info import DensityMatrix, Kraus, Operator, Pauli, Statevector

from optimizer import build_circuit, gate, metrics, reference_hash, score, verify

MAX_NOISE_QUBITS = 3
MAX_NOISE_TASKS = 16
MAX_NOISE_ATTEMPTS = 8
SCORE_DIGITS = 12

# Exaggerated teaching scenarios to make the tradeoff visible. Rates are fixed
# depolarizing parameters, not measured hardware error rates or probabilities of
# incorrect classical output. Every directed pair not listed uses the default.
SCENARIOS = {
    "noisy_direct_link": {
        "num_qubits": 3, "reference": [gate("cx", 0, 2)],
        "noise": {"single_gate_p": 0.001, "default_cx_p": 0.006,
                  "cx_overrides": {"0->2": 0.20}},
    },
    "directional_noise": {
        "num_qubits": 2, "reference": [gate("cx", 0, 1)],
        "noise": {"single_gate_p": 0.001, "default_cx_p": 0.006,
                  "cx_overrides": {"0->1": 0.15}},
    },
    "redundant_controls": {
        "num_qubits": 3,
        "reference": [gate("h", 0), gate("cx", 0, 1), gate("cx", 1, 2),
                      gate("cx", 0, 2), gate("cx", 0, 2)],
        "noise": {"single_gate_p": 0.002, "default_cx_p": 0.02, "cx_overrides": {}},
    },
}


@lru_cache(maxsize=64)
def depolarizing_channel(num_qubits, p):
    """(1-p)rho + p I/d on targeted qubits, represented as Pauli Kraus operators."""
    if num_qubits not in (1, 2) or not 0 <= p <= 1 or not math.isfinite(p):
        raise ValueError("Invalid depolarizing parameters.")
    count = 4 ** num_qubits
    operators = []
    for labels in product("IXYZ", repeat=num_qubits):
        label = "".join(labels)
        weight = p / count + (1 - p if label == "I" * num_qubits else 0)
        if weight:
            operators.append(math.sqrt(weight) * Pauli(label).to_matrix())
    return Kraus(operators)


@lru_cache(maxsize=MAX_NOISE_QUBITS)
def bell_reference(num_qubits):
    if not 1 <= num_qubits <= MAX_NOISE_QUBITS:
        raise ValueError("Noise simulation supports one to three system qubits.")
    pairs = QuantumCircuit(num_qubits * 2)
    for q in range(num_qubits):
        pairs.h(q)
        pairs.cx(q, q + num_qubits)
    return Statevector.from_instruction(pairs)


def noisy_fidelity(reference, candidate, noise):
    """Compute normalized Choi overlap and average gate fidelity with the ideal reference."""
    n = reference.num_qubits
    if candidate.num_qubits != n or not 1 <= n <= MAX_NOISE_QUBITS:
        raise ValueError("Noise simulation supports matching circuits of up to three qubits.")
    paired = bell_reference(n)
    ideal = paired.evolve(Operator(reference), qargs=list(range(n)))
    noisy = DensityMatrix(paired)
    for instruction in candidate.data:
        qs = [candidate.find_bit(q).index for q in instruction.qubits]
        noisy = noisy.evolve(Operator(instruction.operation), qargs=qs)
        if instruction.operation.name == "cx":
            p = noise["cx_overrides"].get(f"{qs[0]}->{qs[1]}", noise["default_cx_p"])
        else:
            p = noise["single_gate_p"]
        if p:
            noisy = noisy.evolve(depolarizing_channel(len(qs), p), qargs=qs)
    process = float(np.clip(np.vdot(ideal.data, noisy.data @ ideal.data).real, 0, 1))
    dimension = 2 ** n
    avg = (dimension * process + 1) / (dimension + 1)
    return {"process_fidelity": process, "average_gate_fidelity": avg,
            "average_gate_infidelity": 1 - avg}


def _objective(fidelity, circuit_metrics):
    return (-round(fidelity["average_gate_fidelity"], SCORE_DIGITS), *score(circuit_metrics))


def _copy(value):
    return json.loads(json.dumps(value, allow_nan=False))


@dataclass
class NoiseTask:
    scenario_id: str
    reference: list
    circuit: QuantumCircuit
    matrix: np.ndarray
    sha: str
    noise: dict
    reference_metrics: dict
    reference_fidelity: dict
    qiskit_baseline: dict
    best: list
    best_metrics: dict
    best_fidelity: dict
    attempts: list = field(default_factory=list)


class NoiseLab:
    def __init__(self):
        self._tasks = {}
        self._lock = RLock()

    def scenarios(self):
        return _copy({"scenarios": [{"id": k, "num_qubits": v["num_qubits"],
                                     "reference": v["reference"], "noise": v["noise"]}
                                    for k, v in SCENARIOS.items()],
                      "objective": "Maximize average gate fidelity under fixed noise; break ties by CX count, depth, total gates.",
                      "max_attempts": MAX_NOISE_ATTEMPTS,
                      "scope": "Synthetic gate-local depolarizing channels; not real hardware."})

    def start(self, scenario_id):
        with self._lock:
            if len(self._tasks) >= MAX_NOISE_TASKS:
                return {"error": "Noise task limit reached; restart server for new tasks."}
            if scenario_id not in SCENARIOS:
                return {"error": "Unknown noise scenario."}
            scenario = _copy(SCENARIOS[scenario_id])
            n = scenario["num_qubits"]
            circuit, normalized = build_circuit(n, scenario["reference"])
            matrix = Operator(circuit).data
            matrix.setflags(write=False)
            noise = scenario["noise"]
            original_metrics = metrics(circuit)
            original_fidelity = noisy_fidelity(circuit, circuit, noise)
            compiled = transpile(circuit, basis_gates=["u","cx"],
                                 optimization_level=3, seed_transpiler=42)
            verification = verify(matrix, compiled)
            baseline = {"method": "Qiskit level 3, u/cx basis, seed 42, no noise-aware routing",
                        "verification": verification, "metrics": metrics(compiled)}
            if verification["equivalent"]:
                baseline["fidelity"] = noisy_fidelity(circuit, compiled, noise)
            task_id = uuid4().hex
            self._tasks[task_id] = NoiseTask(
                scenario_id, normalized, circuit, matrix,
                reference_hash(n, normalized), noise, original_metrics, original_fidelity,
                baseline, normalized, original_metrics, original_fidelity)
            return self.state(task_id)

    def evaluate(self, task_id, candidate):
        with self._lock:
            if task_id not in self._tasks:
                return {"error": "Unknown noise optimization task."}
            task = self._tasks[task_id]
            if len(task.attempts) >= MAX_NOISE_ATTEMPTS:
                return {"error": "Noise attempt budget exhausted."}
            trial = {"attempt": len(task.attempts) + 1, "accepted": False, "updated_best": False}
            try:
                circuit, normalized = build_circuit(task.circuit.num_qubits, candidate)
            except ValueError as exc:
                trial["error"] = str(exc)
            else:
                trial["candidate"] = normalized
                trial["verification"] = verify(task.matrix, circuit)
                trial["accepted"] = trial["verification"]["equivalent"]
                if trial["accepted"]:
                    fidelity = noisy_fidelity(task.circuit, circuit, task.noise)
                    result_metrics = metrics(circuit)
                    trial.update({"fidelity": fidelity, "metrics": result_metrics})
                    trial["average_fidelity_change"] = (
                        fidelity["average_gate_fidelity"] -
                        task.reference_fidelity["average_gate_fidelity"])
                    if _objective(fidelity, result_metrics) < _objective(task.best_fidelity, task.best_metrics):
                        task.best = normalized
                        task.best_metrics = result_metrics
                        task.best_fidelity = fidelity
                        trial["updated_best"] = True
            task.attempts.append(trial)
            return _copy({"task_id": task_id, "reference_sha256": task.sha, **trial,
                          "remaining_attempts": MAX_NOISE_ATTEMPTS-len(task.attempts),
                          "best_fidelity": task.best_fidelity, "best_metrics": task.best_metrics})

    def state(self, task_id):
        with self._lock:
            task = self._tasks.get(task_id)
            if task is None:
                return {"error": "Unknown noise optimization task."}
            return _copy({"task_id": task_id, "scenario_id": task.scenario_id,
                          "num_qubits": task.circuit.num_qubits, "reference": task.reference,
                          "reference_sha256": task.sha, "noise": task.noise,
                          "reference_metrics": task.reference_metrics,
                          "reference_fidelity": task.reference_fidelity,
                          "qiskit_baseline": task.qiskit_baseline,
                          "best_candidate": task.best, "best_metrics": task.best_metrics,
                          "best_fidelity": task.best_fidelity,
                          "attempts": task.attempts,
                          "remaining_attempts": MAX_NOISE_ATTEMPTS-len(task.attempts),
                          "objective": "Maximize average gate fidelity rounded to 12 decimals; tie-break CX count, depth, gates.",
                          "scope": "Deterministic synthetic depolarizing simulations, no hardware data."})
