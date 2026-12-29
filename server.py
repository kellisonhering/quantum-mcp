"""Standalone stdio MCP server for introductory quantum experiments."""
import json
import os

from mcp.server.fastmcp import FastMCP
from qiskit import QuantumCircuit
from qiskit.primitives import StatevectorSampler
from qiskit.transpiler.preset_passmanagers import generate_preset_pass_manager
from qiskit_ibm_runtime import QiskitRuntimeService, SamplerV2 as Sampler

from optimizer import OptimizationLab
from noise_lab import NoiseLab

lab = OptimizationLab()
noise_lab = NoiseLab()
mcp = FastMCP("quantum-mcp")
SHOTS = 1024
MAX_QUBITS = 5


def _get_service():
    token = os.environ.get("IBM_QUANTUM_TOKEN")
    if not token:
        return None
    options = {"channel": "ibm_quantum_platform", "token": token}
    instance = os.environ.get("IBM_QUANTUM_INSTANCE")
    if instance:
        options["instance"] = instance
    return QiskitRuntimeService(**options)


def _build_circuit(description: str, num_qubits: int) -> QuantumCircuit:
    """Build a named circuit from a plain-English description."""
    if not 1 <= num_qubits <= MAX_QUBITS:
        raise ValueError(f"num_qubits must be between 1 and {MAX_QUBITS}.")
    desc = description.lower()
    qc = QuantumCircuit(num_qubits)
    if "ghz" in desc:
        if num_qubits < 2:
            raise ValueError("GHZ requires at least two qubits.")
        qc.h(0)
        for i in range(num_qubits - 1):
            qc.cx(i, i + 1)
    elif "bell" in desc:
        if num_qubits != 2:
            raise ValueError("A Bell pair requires exactly two qubits.")
        qc.h(0)
        qc.cx(0, 1)
    elif "superposition" in desc:
        for i in range(num_qubits):
            qc.h(i)
    else:
        raise ValueError("Supported circuit names are GHZ, Bell pair and superposition.")
    qc.measure_all()
    return qc


def _json(data):
    return json.dumps(data, indent=2)


def _missing_token():
    return _json({"error": "IBM_QUANTUM_TOKEN environment variable not set."})


def _status(job):
    status = job.status()
    return getattr(status, "name", str(status)).upper().removeprefix("JOBSTATUS.")


def _runtime_error(exc):
    # External exceptions can include account details. Keep them out of MCP output.
    return _json({"error": f"IBM Quantum request failed ({type(exc).__name__}). "
                  "Check credentials, instance access, quota and connectivity."})


@mcp.tool()
def run_circuit(description: str, num_qubits: int = 2, use_simulator: bool = True) -> str:
    """Run a GHZ, Bell pair or superposition circuit with 1024 shots.

    Set num_qubits from 1 to 5 (Bell: exactly 2; GHZ: at least 2).
    Default use_simulator=True samples an ideal local statevector without an IBM
    account. Set False only when the user explicitly wants a hardware submission;
    this consumes IBM Quantum quota and may incur charges.
    Returns JSON with measurement counts or a hardware job ID and status.
    """
    try:
        qc = _build_circuit(description, num_qubits)
    except ValueError as exc:
        return _json({"error": str(exc)})

    if use_simulator:
        result = StatevectorSampler().run([qc], shots=SHOTS).result()
        return _json({
            "mode": "simulator",
            "description": description,
            "num_qubits": num_qubits,
            "shots": SHOTS,
            "counts": result[0].data.meas.get_counts(),
            "message": "Ideal local simulation complete (no device noise).",
        })

    try:
        service = _get_service()
        if service is None:
            return _missing_token()
        backend = service.least_busy(operational=True, simulator=False,
                                     min_num_qubits=num_qubits)
        isa_circuit = generate_preset_pass_manager(
            backend=backend, optimization_level=1
        ).run(qc)
        job = Sampler(mode=backend).run([isa_circuit], shots=SHOTS)
        return _json({
            "mode": "real_device",
            "job_id": job.job_id(),
            "backend": backend.name,
            "status": "SUBMITTED",
            "message": "Job submitted. Use get_job_status and get_job_result with the job_id.",
        })
    except Exception as exc:
        return _runtime_error(exc)


@mcp.tool()
def get_job_status(job_id: str) -> str:
    """Check the current status of a previously submitted IBM Quantum job."""
    try:
        service = _get_service()
        if service is None:
            return _missing_token()
        job = service.job(job_id)
        return _json({"job_id": job_id, "status": _status(job),
                      "backend": job.backend().name})
    except Exception as exc:
        return _runtime_error(exc)


@mcp.tool()
def get_job_result(job_id: str) -> str:
    """Retrieve measurement counts for a completed IBM Quantum job without resubmitting it."""
    try:
        service = _get_service()
        if service is None:
            return _missing_token()
        job = service.job(job_id)
        status = _status(job)
        if status != "DONE":
            return _json({"job_id": job_id, "status": status,
                          "message": "No completed result available. Check job status."})
        counts = job.result()[0].data.meas.get_counts()
        return _json({"job_id": job_id, "status": "DONE", "counts": counts})
    except Exception as exc:
        return _runtime_error(exc)


@mcp.tool()
def list_optimization_challenges() -> str:
    """List fixed circuit optimization exercises, supported gates and scoring rules."""
    return _json(lab.list_challenges())


@mcp.tool()
def start_optimization(challenge_id: str = "ghz_redundant",
                       num_qubits: int | None = None,
                       reference: list[dict] | None = None) -> str:
    """Start an offline optimization task with a frozen reference and 12 attempts.

    Use a listed challenge_id, or "custom" with num_qubits and a reference gate list.
    Gate example: {"gate": "cx", "qubits": [0, 1]}. Rotation gates have a params list
    in radians. The original circuit, objective and reference hash cannot be changed.
    Returns the reference, fixed score order and independently verified Qiskit baseline.
    """
    return _json(lab.start(challenge_id, num_qubits, reference))


@mcp.tool()
def evaluate_optimization(task_id: str, candidate: list[dict]) -> str:
    """Verify a proposed gate list against the task's full fixed reference unitary.

    Only equivalent candidates receive a score. The best verified result is updated
    only if CX count, then depth, then gate count improve (lexicographic order).
    Invalid proposals consume an attempt. All evaluation is local and offline.
    """
    return _json(lab.evaluate(task_id, candidate))


@mcp.tool()
def get_optimization_state(task_id: str) -> str:
    """Retrieve the original reference, best verified candidate, and attempt history.

    Task state is in memory for the running MCP server; export this JSON to keep it.
    This does not invoke IBM hardware.
    """
    return _json(lab.state(task_id))


@mcp.tool()
def list_noise_scenarios() -> str:
    """List small synthetic noisy-device scenarios, gate error parameters and scoring rules."""
    return _json(noise_lab.scenarios())


@mcp.tool()
def start_noise_optimization(scenario_id: str = "noisy_direct_link") -> str:
    """Freeze a reference circuit and simulated noise profile for a bounded offline task.

    Noise profiles are deliberately synthetic, not IBM hardware measurements.
    Returns the reference, its simulated fidelity, and conventional Qiskit baseline.
    """
    return _json(noise_lab.start(scenario_id))


@mcp.tool()
def evaluate_noise_candidate(task_id: str, candidate: list[dict]) -> str:
    """Check ideal full-unitary equivalence before scoring under the fixed synthetic noise.

    Optimize average gate fidelity; ties favor lower CX count, depth, and gate count.
    Even a longer circuit may be preferable if it avoids a noisy connection.
    """
    return _json(noise_lab.evaluate(task_id, candidate))


@mcp.tool()
def get_noise_optimization_state(task_id: str) -> str:
    """Get the fixed reference/noise profile, best verified circuit and attempt history."""
    return _json(noise_lab.state(task_id))


if __name__ == "__main__":
    mcp.run(transport="stdio")
