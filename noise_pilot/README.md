# Synthetic noise-aware AI trial (December 29, 2026)

The previous pilot asked an AI agent to minimize logical gate count and depth. This experiment asks it to preserve the same ideal computation while maximizing **simulated average gate fidelity** on a fictional device, including deliberately unreliable controlled-gate directions. A shorter circuit is not always the most reliable option under such a model.

Before the trial, the scenario manifest was frozen. A fresh ChatGPT agent, without prior project context, received the three toy reference circuits, synthetic per-gate noise parameters, gate allowlist, and objective. It was instructed not to access files or tools and was not shown the conventional Qiskit baseline or prepared answers. The orchestrator relayed actual candidate JSON to the standalone MCP over stdio. The verifier independently checked the entire ideal unitary first; only equivalent circuits were given a noise score. The agent proposed three candidates in round one, received feedback and declined further revisions in the optional second round. The agent's exact model identity was not independently disclosed by the serving environment.

## Result

| Scenario | Original gates | AI gates | Original simulated fidelity | Conventional Qiskit baseline fidelity | AI simulated fidelity |
| --- | ---: | ---: | ---: | ---: | ---: |
| Noisy direct direction | 1 | 5 | 83.33% | 83.33% | 99.24% |
| Directional noise | 1 | 5 | 88.75% | 88.75% | 99.31% |
| Redundant controls | 5 | 3 | 93.40% | 96.57% | 96.57% |

Every proposed circuit passed ideal-operator equivalence. In the first two scenarios the agent chose to reverse the direction of a controlled-NOT and compensate using four Hadamard gates. This added instructions but avoided the high-noise direction. In the third scenario it removed two redundant controlled-NOTs.

The comparison is with the ordinary Qiskit level-3 compiler targeting the U/CX basis without device-specific noise-aware routing, not with a state-of-the-art noise-aware compiler. Two scenarios are variations on the same identity. All three use exaggerated synthetic parameters, no real hardware, no measured noise, no repeated models, and no representative benchmark dataset. Average gate fidelity is a mathematical score of closeness to the ideal operation, not the probability that a particular measured answer is correct. This demonstrates a controlled AI proposal/feedback workflow, not a discovery about real devices or quantum error correction.

The frozen `scenarios.json` and actual `noise_result.json` preserve every proposal, its reference hash, noise model, mathematical checks, simulated score and baseline. No paid model API or hardware was used.

## Replay

```sh
python noise_pilot/run_noise_pilot.py --replay noise_pilot/noise_result.json
```

The replay starts the actual MCP server, reproduces its verification and fidelity scores to within numerical tolerance, and saves an untracked local JSON report. It does not call a model API. To try a new agent, run without `--replay`, provide the printed references to an agent that cannot see the recorded answers, and enter its proposed candidate JSON, optionally followed by one revision.
