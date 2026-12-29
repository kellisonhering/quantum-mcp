# Blinded circuit optimization pilot (December 29, 2026)

This small pilot asks whether an AI agent can use the new optimization workflow to simplify unfamiliar circuits without changing their mathematical operation. We selected three new toy circuit references before prompting a separate ChatGPT agent started without the preceding project discussion. The agent received only the reference circuits and allowed gates/objective, not Qiskit scores, prepared solutions, project files or verifier source. It was instructed not to use tools or external resources. The orchestrator relayed its actual proposals through the MCP stdio interface and relayed verification feedback back to the agent. The model identifier was not independently disclosed by the serving environment. This was not a Codex CLI run.

Each case allowed two attempts. The agent made one candidate proposal for each of the three cases, received feedback, and chose not to revise in the second round. `cases.json` is the fixed input manifest; `pilot_result.json` contains the actual candidates, verifier feedback, reference hashes, and Qiskit results. The built-in numerical verifier checks full-unitary equivalence up to global phase at absolute tolerance 1e-9. No hardware jobs or paid model APIs were used; the separate AI agent used existing ChatGPT access.

## Results

| Case | Reference (CX / depth / gates) | AI candidate (CX / depth / gates) | Qiskit baseline (CX / depth / gates) |
| --- | --- | --- | --- |
| pilot-01 | 4 / 6 / 9 | 2 / 5 / 5 | 2 / 5 / 5 |
| pilot-02 | 2 / 7 / 9 | 2 / 3 / 4 | 2 / 5 / 7 |
| pilot-03 | 8 / 11 / 13 | 2 / 3 / 3 | 2 / 3 / 3 |

All three proposed replacements passed the numerical verifier, as did all three conventional baselines. On these three selected references, the AI found a lexicographically better solution than the Qiskit level-3 baseline on one case and matched it on two. Total logical gates went from 31 in the original circuits to 12 in the agent's circuits (about 61% fewer); the Qiskit baseline total was 15. The inputs were intentionally inefficient to teach the workflow, not sampled from a representative benchmark. Reducing logical gates does not establish lower real-device error rates, costs, runtimes or quantum advantage.

The pilot has only three cases, one agent session, no repeated seeds, and no hardware execution. The optimizer was blinded to baseline scores and known answers as described, not tested under a formal isolation/security framework. The result demonstrates the end-to-end evaluation loop; it is not a general performance comparison or a claim of a new quantum algorithm.

## Replay the recorded proposals

From the repository root, after installing requirements:

```sh
python pilot/run_pilot.py --replay pilot/pilot_result.json
```

This replays the exact submitted candidates locally through MCP and writes an untracked `pilot_result.local.json`. It does not invoke the AI agent again, and minor floating-point residuals can vary across platforms. To conduct another trial, run without `--replay`, provide the references to a fresh agent, and enter its candidate JSON when the runner prompts. The final report reveals the conventional baseline.
