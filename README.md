# Quantum MCP

A small Model Context Protocol (MCP) server that lets AI agents run introductory quantum circuits, inspect their measurement counts, and submit or retrieve jobs on IBM Quantum hardware.

**Originally developed in April 2026.** The server first appears in [the April 22, 2026 Agentics commit](https://github.com/kellisonhering/agentics_app/commit/9c11ba6388d13109f65f2570c009bf3a2676e232) (US Central time). It was originally part of [Agentics](https://github.com/kellisonhering/agentics_app/tree/main/quantum-mcp), a SwiftUI AI-agent client. Extracted into this standalone repository on December 29, 2026, so it can be used with any MCP client supporting stdio, without installing Agentics.

## Tools

| Tool | Purpose |
| --- | --- |
| `run_circuit` | Build and sample a named circuit locally, or explicitly submit to an IBM Quantum device. |
| `get_job_status` | Check the status of a previously submitted hardware job. |
| `get_job_result` | Retrieve measurement counts from a completed hardware job. |
| `list_optimization_challenges` | Discover built-in circuit exercises, supported gates and limits. |
| `start_optimization` | Freeze a reference circuit and create a bounded optimization task. |
| `evaluate_optimization` | Verify and score an agent's proposed circuit against that reference. |
| `get_optimization_state` | Return the best verified candidate and complete attempt history. |
| `list_noise_scenarios` | Discover teaching scenarios with fixed synthetic gate noise. |
| `start_noise_optimization` | Freeze a reference circuit and a synthetic noise profile. |
| `evaluate_noise_candidate` | Check full-unitary equivalence, then simulate noisy execution and score fidelity. |
| `get_noise_optimization_state` | Return the reference, best verified noisy candidate, fidelity and attempt history. |

Supported circuit templates:

- **Bell pair** (2 qubits): Hadamard followed by a controlled-NOT.
- **GHZ** (2–5 qubits): a Hadamard and a chain of controlled-NOT gates.
- **Superposition** (1–5 qubits): Hadamard on every qubit.

The server recognizes these named templates rather than interpreting arbitrary quantum algorithms. Each execution uses 1,024 shots. The default is **ideal local statevector simulation**, which requires no IBM account and does not model hardware noise.

## Installation

Python 3.14 was used to verify this release. From a terminal:

```sh
git clone https://github.com/kellisonhering/quantum-mcp.git
cd quantum-mcp
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Run the server over standard input/output:

```sh
python server.py
```

Configure your MCP client to launch the server with the virtual environment's Python executable. For example, a client that accepts an `mcpServers` JSON configuration:

```json
{
  "mcpServers": {
    "quantum": {
      "command": "/absolute/path/to/quantum-mcp/.venv/bin/python",
      "args": ["/absolute/path/to/quantum-mcp/server.py"]
    }
  }
}
```

The same server can be connected to a client through its own stdio configuration.

## Example

Ask your agent to simulate a three-qubit GHZ state, or invoke the tool with these arguments:

```json
{
  "description": "GHZ state",
  "num_qubits": 3,
  "use_simulator": true
}
```

The ideal simulator returns counts containing only `000` and `111`, totaling 1,024 shots. An illustrative result might be:

```json
{
  "mode": "simulator",
  "description": "GHZ state",
  "num_qubits": 3,
  "shots": 1024,
  "counts": {"000": 507, "111": 517}
}
```

Counts vary between runs. This is a classical simulation of quantum measurement probabilities, not a run on quantum hardware.

## Verified AI-agent circuit optimization

An MCP client can now iteratively propose shorter or shallower unitary circuits, while the server independently checks correctness. Inspired by the approach in [Automating quantum circuit optimization with AI agents](https://arxiv.org/abs/2610.31352) (Crichigno and Flammia, October 2026), this is a small, offline implementation of the proposal/evaluation pattern, not a replication of that paper's research results.

1. Call `list_optimization_challenges` to discover the exercises and gate format.
2. Call `start_optimization` with a challenge ID, or use `"custom"` with a user-supplied reference and qubit count. The server freezes the reference, stores its SHA-256 fingerprint and computes a seeded conventional compiler baseline (Qiskit level 3, U/CX basis, seed 42).
3. An agent proposes a candidate using `evaluate_optimization`. It receives correctness feedback and objective measurements. A wrong candidate cannot receive a score or become the best solution.
4. Repeat within the 12-attempt budget; call `get_optimization_state` to retrieve the original, best verified version, baseline and all attempts. State is held in the running process only; export the JSON if you need to retain it.

The objective is lexicographic: minimize CX count first, then circuit depth, then total gate count. Each circuit uses only allowlisted gates; all two-qubit interactions must be expressed as CX, and rotation parameters are in radians. Up to five qubits and 128 gates are supported, with 32 task sessions per server process. The gate list is data, not executable source code.

Unlike comparison of output histograms, the verifier compares the **entire unitary matrix** up to global phase at an absolute tolerance of 1e-9. This matters: a phase error can be invisible if you measure only one particular prepared state. The check is numerical, not a formal symbolic proof, and is deliberately bounded to small circuits because full-unitary verification scales exponentially.

### Reproducible teaching demonstration

Run:

```sh
python examples/run_optimization_demo.py
```

The script replays deliberately incorrect and known correct candidate circuits through a real MCP stdio client. The [recorded result](examples/optimization_demo.json) includes the reference hash, verification residuals and measurements for every attempt. The four examples are scripted teaching exercises, not an autonomous model benchmark or evidence of quantum advantage.

| Challenge | Reference gates | Verified candidate gates | Qiskit baseline gates |
| --- | ---: | ---: | ---: |
| Redundant GHZ | 7 | 3 | 3 |
| Reverse CNOT | 5 | 1 | 5 |
| Redundant SWAP | 5 | 3 | 3 |
| Rotation merge | 4 | 1 | 1 |

All four proposed replacements passed full-unitary checks; all four incorrect identity proposals were rejected. The Qiskit baseline comparison is specific to the small circuits and pinned software versions, with no claim that this workflow generally outperforms Qiskit. Gate count and depth are logical proxies only, not measured hardware fidelity, latency or costs.

Example agent prompt:

> Start the reverse_cx optimization challenge. Inspect the original gate list, propose an equivalent candidate, check it with the verifier, then report the best verified solution and compare its objective with the Qiskit baseline. Do not submit hardware jobs.

### First blinded AI-agent pilot

The [December 29 pilot](pilot/README.md) tested a separate AI agent on three new teaching circuits, with the Qiskit baseline withheld during candidate proposals. All three candidates passed the verifier: two matched the seeded Qiskit baseline and one improved on its logical depth and gate count. The recorded candidates and feedback can be replayed through MCP without a model API or quantum hardware. This is a tiny proof-of-workflow pilot, not a general benchmark.

### Expanded blinded benchmark

The [12-case logical circuit pilot](benchmark/README.md) extended the first experiment using a fixed set of three-to-five-qubit references and one proposal per case. All 12 proposals passed the verifier and improved the original circuit. Seven improved on the seeded conventional Qiskit baseline under the fixed objective and five tied it; combined logical gate count was 108 before, 44 for the agent candidates and 55 for the conventional baseline. This is a small, synthetic, one-agent-session comparison, **not** evidence of general optimizer superiority. The whole manifest and candidate record are available for replay.

## Noise-aware optimization

Shorter does not necessarily mean more reliable. Quantum MCP also exposes fixed synthetic device profiles to the external AI agent: a single-qubit depolarizing parameter and direction-specific two-qubit (CX) parameters. An agent can test whether an equivalent circuit that avoids an unreliable connection is better, even if it uses more gates.

Start with `list_noise_scenarios`, then `start_noise_optimization`, submit candidates with `evaluate_noise_candidate`, and retrieve the record with `get_noise_optimization_state`. As before, incorrect ideal circuits get no score. The objective is to maximize average gate fidelity (rounded to 12 decimals), with CX count, depth and gate count as tie-breakers.

The simulator uses exact density-matrix evolution within floating-point precision for at most three system qubits and a noiseless entangled reference register. It applies an independent depolarizing channel after each ideal gate, compares the resulting normalized Choi state to the ideal one and converts process fidelity to average gate fidelity. See [Qiskit's quantum information reference](https://quantum.cloud.ibm.com/docs/en/api/qiskit/quantum_info) for definitions. This is a synthetic demonstration, not calibrated device noise or measured hardware reliability. The fixed teaching scenarios deliberately exaggerate different error risks to show the tradeoff. No real hardware or model API is called by the simulator. No claims of physical error correction, hardware performance, or quantum advantage are made.

The [synthetic noise-aware trial](noise_pilot/README.md) recorded three independently verified AI proposals. In two deliberately noisy scenarios, longer but equivalent circuits avoided high-error directions and improved modeled average gate fidelity from 83.33% to 99.24% and 88.75% to 99.31%, respectively. A third matched the conventional compiler by removing redundant operations. Reproducible replay is local; these are not measured hardware error reductions.

## Optional IBM Quantum hardware access

Create an IBM Quantum account and find your API key and, if needed, instance CRN using the [IBM Quantum documentation](https://quantum.cloud.ibm.com/docs/en/guides/initialize-account).

Provide these environment variables to the server process through your MCP client's secure configuration or local environment:

- `IBM_QUANTUM_TOKEN`: your IBM Cloud API key
- `IBM_QUANTUM_INSTANCE`: optional instance identifier or CRN

Do not commit credentials or put them in shared configuration files. Real hardware execution is opt-in: set `use_simulator` to `false` only when you want to consume IBM Quantum usage/quota (charges may apply). The server selects an available device with enough qubits, transpiles the circuit into backend-supported instructions, and submits a Sampler V2 job. Save its job ID, then call `get_job_status` or `get_job_result`.

Hardware submission and retrieval paths are covered by mock tests. **No live IBM Quantum device was called during the standalone release verification.**

## Development and testing

```sh
python -m unittest discover -s tests -v
```

Tests cover Bell, GHZ and superposition measurement distributions, input validation, missing credentials, mocked hardware transpilation/submission and status/result retrieval, sanitized runtime errors, full-unitary verification (including global phase and false matches), fixed references, bounded attempts, independent task state, noise channels checked against analytic fidelities, rejection of incorrect noisy candidates, and end-to-end MCP stdio calls. The tests do not require credentials or hardware quota.

## Scope

This is a focused experimental integration, not a general quantum-program compiler or a production gateway. The Python server, circuit templates and job tools derive from the original Agentics implementation. This standalone version updates the local simulator and IBM Runtime connection path, adds input checks and reproducible tests, and provides a verified circuit optimization harness. The optimization and noise harnesses do not autonomously call a model; an external agent uses them through MCP.

## License

MIT, inherited from Agentics.
