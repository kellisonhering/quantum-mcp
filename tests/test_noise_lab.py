import unittest
from unittest.mock import patch
from qiskit.quantum_info import Operator, average_gate_fidelity

from noise_lab import (MAX_NOISE_ATTEMPTS, NoiseLab, depolarizing_channel,
                       noisy_fidelity)
from optimizer import build_circuit, gate


class NoiseTests(unittest.TestCase):
    def setUp(self):
        self.lab = NoiseLab()

    def test_zero_noise_and_analytic_single_qubit(self):
        circuit, _ = build_circuit(1, [gate("h", 0)])
        noise = {"single_gate_p": 0.0, "default_cx_p": 0.0, "cx_overrides": {}}
        self.assertAlmostEqual(noisy_fidelity(circuit, circuit, noise)["average_gate_fidelity"], 1)
        noise["single_gate_p"] = .2
        result = noisy_fidelity(circuit, circuit, noise)
        # A 1-qubit depolarizing channel has F_avg = 1 - p/2.
        self.assertAlmostEqual(result["average_gate_fidelity"], .9)
        direct_channel = depolarizing_channel(1, .2).compose(Operator(circuit), front=True)
        self.assertAlmostEqual(result["average_gate_fidelity"],
                               average_gate_fidelity(direct_channel, Operator(circuit)))

    def test_two_qubit_analytic(self):
        circuit, _ = build_circuit(2, [gate("cx", 0, 1)])
        noise = {"single_gate_p": 0., "default_cx_p": .2, "cx_overrides": {}}
        self.assertAlmostEqual(noisy_fidelity(circuit, circuit, noise)["average_gate_fidelity"], .85)

    def test_bridge_uses_more_gates_but_higher_fidelity(self):
        s = self.lab.start("noisy_direct_link")
        bridge = [gate("cx", 0, 1), gate("cx", 1, 2), gate("cx", 0, 1), gate("cx", 1, 2)]
        r = self.lab.evaluate(s["task_id"], bridge)
        self.assertTrue(r["accepted"])
        self.assertTrue(r["updated_best"])
        self.assertGreater(r["metrics"]["cx_count"], s["reference_metrics"]["cx_count"])
        self.assertGreater(r["average_fidelity_change"], .1)
        self.assertAlmostEqual(r["fidelity"]["average_gate_fidelity"], .980171340954)
        self.assertTrue(s["qiskit_baseline"]["verification"]["equivalent"])
        self.assertAlmostEqual(s["qiskit_baseline"]["fidelity"]["average_gate_fidelity"],
                               s["reference_fidelity"]["average_gate_fidelity"])

    def test_reverse_direction_candidate(self):
        s = self.lab.start("directional_noise")
        r = self.lab.evaluate(s["task_id"], [
            gate("h",0), gate("h",1), gate("cx",1,0), gate("h",0), gate("h",1)])
        self.assertTrue(r["accepted"])
        self.assertGreater(r["average_fidelity_change"], .1)

    def test_reject_wrong_ideal_even_if_fewer_gates(self):
        s = self.lab.start("noisy_direct_link")
        r = self.lab.evaluate(s["task_id"], [])
        self.assertFalse(r["accepted"])
        self.assertNotIn("fidelity", r)
        self.assertFalse(r["updated_best"])

    def test_reference_fixed_and_budget(self):
        s = self.lab.start("noisy_direct_link")
        s["noise"]["cx_overrides"]["0->2"] = 0
        s["reference"].clear()
        current = self.lab.state(s["task_id"])
        self.assertEqual(current["noise"]["cx_overrides"]["0->2"], .2)
        self.assertEqual(len(current["reference"]), 1)
        for _ in range(MAX_NOISE_ATTEMPTS):
            self.lab.evaluate(s["task_id"], [])
        self.assertIn("error", self.lab.evaluate(s["task_id"], current["reference"]))

    def test_same_candidate_not_improvement(self):
        s = self.lab.start("redundant_controls")
        r = self.lab.evaluate(s["task_id"], s["reference"])
        self.assertTrue(r["accepted"])
        self.assertAlmostEqual(r["average_fidelity_change"], 0)
        self.assertFalse(r["updated_best"])

    def test_noisy_scenario_limits(self):
        self.assertIn("error", self.lab.start("unknown"))
        self.assertIn("error", self.lab.state("unknown"))
        self.assertIn("error", self.lab.evaluate("unknown", []))
        with patch("noise_lab.MAX_NOISE_TASKS", 1):
            self.lab.start("directional_noise")
            self.assertIn("error", self.lab.start("noisy_direct_link"))


if __name__ == "__main__":
    unittest.main()
