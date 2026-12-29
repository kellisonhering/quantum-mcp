# Expanded blinded logical circuit benchmark (December 29, 2026)

This experiment extends the initial three-case pilot to twelve fixed cases, spanning three to five qubits. It tests the proposal/verification workflow with more varied inputs and records all cases, including cases on which the model might fail.

## Protocol

- The case generator uses fixed seed 20261229, four circuits with inserted inverse operations, four structured algebra cases and four unmodified pseudorandom circuits. The input manifest and the category assignment were fixed before obtaining the agent's candidates. All 12 generated circuits were retained without filtering for compiler outcomes.
- A fresh separate ChatGPT agent, without prior project context, saw the twelve reference sequences, gate syntax and scoring rule. It was instructed not to access any other tools, source or external information. It did not see the conventional baseline, categories or prepared solutions.
- Each case had **one** candidate attempt. The agent supplied gates as compact arrays; the orchestrator converted them mechanically to the MCP gate-object format without correcting any operations. All proposals were relayed to the actual MCP verifier. No feedback-driven revisions were given during this larger trial.
- Correctness requires full-unitary numerical equivalence up to global phase at absolute tolerance 1e-9. Only equivalent candidates receive scores. The objective is lexicographic: lower CX count, then depth, then total logical gate count. Compare with Qiskit level 3 using U/CX basis, seed 42, no hardware target or noise model.
- No live quantum hardware or paid model API was used. The exact independently serving AI model identity was not disclosed; this was a ChatGPT agent, not a Codex CLI run.

## Results

All 12 AI candidates passed the independent verifier and improved on their original reference. Seven also improved on the conventional Qiskit baseline under the predefined scoring order; five tied it. No candidate was discarded or retried. Combined gate counts: original references 108, AI candidates 44, conventional Qiskit baseline 55.

| Case | Reference CX/depth/gates | AI CX/depth/gates | Qiskit CX/depth/gates | Outcome |
| --- | ---: | ---: | ---: | --- |
| 01 | 2/7/10 | 0/1/2 | 0/1/2 | Tie |
| 02 | 5/7/10 | 3/3/5 | 3/5/6 | Better |
| 03 | 2/5/10 | 2/3/5 | 2/3/6 | Better |
| 04 | 3/6/10 | 1/2/4 | 1/3/4 | Better |
| 05 | 1/3/7 | 1/1/2 | 1/3/6 | Better |
| 06 | 4/5/6 | 1/3/4 | 1/3/5 | Better |
| 07 | 4/6/7 | 1/2/2 | 4/4/5 | Better |
| 08 | 2/4/7 | 0/1/1 | 0/1/1 | Tie |
| 09 | 3/5/11 | 1/2/4 | 1/2/4 | Tie |
| 10 | 1/4/9 | 1/2/4 | 1/2/4 | Tie |
| 11 | 4/7/10 | 2/3/5 | 2/3/5 | Tie |
| 12 | 2/5/11 | 2/3/6 | 2/4/7 | Better |

This is a deliberately small engineering pilot, not a representative scientific benchmark or a claim of general AI/compiler superiority. The inserted-identity and structured families favor small algebraic reasoning tasks, and even the random circuits are short. Results depend on the single agent session, pinned compiler configuration, gate set and fixed objective. A general comparison would need larger and independently selected circuit families, multiple model runs and seeds, strong alternative optimizers, hardware-aware compilation, and cost tracking. Logical depth/gate count is not measured device latency or physical error rate. No quantum advantage was demonstrated.

## Reproduce

The fixed `cases.json`, categories and `result.json` record the exact inputs, all submitted candidates, full-unitary verification diagnostics, baseline scores and outcomes. The case generator is included; it regenerates the manifest using the fixed seed. The result can be independently replayed through MCP without a model API:

```sh
python benchmark/generate_cases.py
python pilot/run_pilot.py --cases benchmark/cases.json --replay benchmark/result.json
python benchmark/summarize.py
```

Replaying tests the recorded candidate lists, not the AI's ability to rediscover them. GitHub Actions runs the independent replay.
