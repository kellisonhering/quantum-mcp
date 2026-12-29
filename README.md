# Quantum MCP

A small Model Context Protocol (MCP) server that lets AI agents run introductory quantum circuits, inspect their measurement counts, and submit or retrieve jobs on IBM Quantum hardware.

**Originally developed in April 2026.** The server first appears in [the April 22, 2026 Agentics commit](https://github.com/kellisonhering/agentics_app/commit/9c11ba6388d13109f65f2570c009bf3a2676e232) (US Central time). It was originally part of [Agentics](https://github.com/kellisonhering/agentics_app/tree/main/quantum-mcp), a SwiftUI AI-agent client. Extracted into this standalone repository on December 29, 2026, so it can be used with any MCP client supporting stdio, without installing Agentics.

## Tools

| Tool | Purpose |
| --- | --- |
| `run_circuit` | Build and sample a named circuit locally, or explicitly submit to an IBM Quantum device. |
| `get_job_status` | Check the status of a previously submitted hardware job. |
| `get_job_result` | Retrieve measurement counts from a completed hardware job. |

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

Tests cover Bell, GHZ and superposition measurement distributions, input validation, missing credentials, mocked hardware transpilation/submission and status/result retrieval, sanitized runtime errors, and an end-to-end MCP stdio connection. The tests do not require credentials or hardware quota.

## Scope

This is a focused experimental integration, not a general quantum-program compiler or a production gateway. The Python server, circuit templates and job tools derive from the original Agentics implementation. This standalone version updates the local simulator and IBM Runtime connection path, adds input checks, and includes reproducible tests.

## License

MIT, inherited from Agentics.
