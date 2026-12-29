import math
import unittest
from unittest.mock import patch

from optimizer import (ATOL, MAX_ATTEMPTS, MAX_GATES,
                       OptimizationLab, build_circuit, gate)


class OptimizationTests(unittest.TestCase):
    def setUp(self):
        self.lab = OptimizationLab()

    def start(self, challenge_id="ghz_redundant"):
        state = self.lab.start(challenge_id)
        self.assertNotIn("error", state)
        self.assertTrue(state["qiskit_baseline"]["verification"]["equivalent"])
        return state

    def test_fixed_reference_and_improvement(self):
        state = self.start()
        task_id = state["task_id"]
        self.assertTrue(self.lab.evaluate(task_id, state["reference"])["accepted"])
        better = [gate("h", 0), gate("cx", 0, 1), gate("cx", 1, 2)]
        result = self.lab.evaluate(task_id, better)
        self.assertTrue(result["accepted"])
        self.assertTrue(result["updated_best"])
        self.assertFalse(result["beats_qiskit_baseline"])
        self.assertEqual(result["metrics"], {"cx_count": 2, "depth": 3, "gate_count": 3})
        wrong = self.lab.evaluate(task_id, better + [gate("z", 0)])
        # Z changes phase but not computational-basis measurement counts.
        self.assertFalse(wrong["accepted"])
        self.assertNotIn("metrics", wrong)
        self.assertFalse(wrong["updated_best"])
        repeat = self.lab.evaluate(task_id, state["reference"])
        self.assertFalse(repeat["updated_best"])
        final = self.lab.state(task_id)
        self.assertEqual(final["reference_sha256"], state["reference_sha256"])
        self.assertEqual(final["reference"], state["reference"])
        self.assertEqual(final["best_candidate"], better)
        self.assertEqual(len(final["attempts"]), 4)

    def test_full_unitary_rejects_same_zero_input(self):
        state = self.lab.start("custom", 1, [gate("z", 0)])
        outcome = self.lab.evaluate(state["task_id"], [])
        self.assertFalse(outcome["accepted"])
        self.assertNotIn("metrics", outcome)

    def test_global_phase_is_irrelevant(self):
        state = self.lab.start("custom", 1, [gate("rz", 0, params=[2*math.pi])])
        outcome = self.lab.evaluate(state["task_id"], [])
        self.assertTrue(outcome["accepted"])
        self.assertLess(outcome["verification"]["max_element_error"], ATOL)
        self.assertTrue(outcome["updated_best"])

    def test_reverse_control_challenge(self):
        state = self.start("reverse_cx")
        result = self.lab.evaluate(state["task_id"], [gate("cx", 1, 0)])
        self.assertTrue(result["accepted"])
        self.assertTrue(result["beats_qiskit_baseline"])
        self.assertEqual(result["metrics"]["gate_count"], 1)

    def test_swap_and_rotation_challenges(self):
        for name, candidate in [
            ("swap_redundant", [gate("cx", 0, 1), gate("cx", 1, 0), gate("cx", 0, 1)]),
            ("rotation_merge", [gate("rz", 0, params=[math.pi/2])]),
        ]:
            with self.subTest(name=name):
                state = self.start(name)
                result = self.lab.evaluate(state["task_id"], candidate)
                self.assertTrue(result["accepted"])
                self.assertTrue(result["updated_best"])

    def test_no_reference_override(self):
        self.assertIn("error", self.lab.start("ghz_redundant", 1, []))
        self.assertIn("error", self.lab.start("custom", 6, []))
        self.assertIn("error", self.lab.start("does-not-exist"))
        self.assertIn("error", self.lab.start("custom"))

    def test_reject_invalid_gate_inputs(self):
        cases = [
            [gate("cx", 0, 0)], [gate("cx", 0, 5)], [gate("x", True)],
            [gate("measure", 0)], [gate("rx", 0, params=[float("nan")])],
            [gate("rx", 0, params=[float("inf")])], [gate("rx", 0)],
            [gate("h", 0, params=[1])], [gate("x", 0)] * (MAX_GATES + 1),
            [{"gate": "x", "qubits": [0], "code": "not a supported field"}],
            [gate("swap", 0, 1)], [gate("u", 0, params=[0, 0])],
        ]
        for candidate in cases:
            with self.subTest(candidate=str(candidate)[:80]):
                with self.assertRaises(ValueError):
                    build_circuit(3, candidate)

    def test_budget_and_invalid_consumes_attempt(self):
        state = self.start()
        task_id = state["task_id"]
        bad = self.lab.evaluate(task_id, [gate("measure", 0)])
        self.assertFalse(bad["accepted"])
        self.assertEqual(bad["remaining_attempts"], MAX_ATTEMPTS - 1)
        for _ in range(MAX_ATTEMPTS - 1):
            self.lab.evaluate(task_id, [])
        self.assertIn("error", self.lab.evaluate(task_id, state["reference"]))
        self.assertEqual(self.lab.state(task_id)["remaining_attempts"], 0)
        self.assertIn("error", self.lab.state("missing"))

    def test_session_limit(self):
        with patch("optimizer.MAX_TASKS", 1):
            self.start()
            self.assertIn("error", self.lab.start("reverse_cx"))

    def test_sessions_independent_and_snapshots_do_not_mutate(self):
        a = self.start()
        b = self.start()
        a["reference"].clear()
        a["best_metrics"]["depth"] = -99
        result = self.lab.evaluate(a["task_id"], [gate("h", 0), gate("cx", 0, 1), gate("cx", 1, 2)])
        result["candidate"].clear()
        result["best_metrics"]["depth"] = -99
        self.assertEqual(self.lab.state(a["task_id"])["best_metrics"]["depth"], 3)
        self.assertEqual(len(self.lab.state(a["task_id"])["best_candidate"]), 3)
        self.assertEqual(self.lab.state(b["task_id"])["remaining_attempts"], MAX_ATTEMPTS)
        self.assertEqual(self.lab.state(b["task_id"])["reference_metrics"]["depth"], 5)


if __name__ == "__main__":
    unittest.main()
