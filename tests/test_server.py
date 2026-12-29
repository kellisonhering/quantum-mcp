import json
import os
import unittest
from unittest.mock import MagicMock, patch
from qiskit.providers import JobStatus
import server


class ServerTests(unittest.TestCase):
    def test_bell_and_ghz_simulated(self):
        for name, n in [("Bell pair", 2), ("GHZ", 3), ("GHZ", 5)]:
            with self.subTest(name=name, n=n):
                result = json.loads(server.run_circuit(name, n))
                counts = result["counts"]
                self.assertEqual(result["mode"], "simulator")
                self.assertEqual(sum(counts.values()), 1024)
                self.assertEqual(set(counts), {"0"*n, "1"*n})

    def test_superposition(self):
        result = json.loads(server.run_circuit("superposition", 2))
        self.assertEqual(sum(result["counts"].values()), 1024)
        self.assertEqual(set(result["counts"]), {"00","01","10","11"})

    def test_invalid_inputs(self):
        for name, n in [("Bell", 1), ("Bell", 3), ("GHZ", 1), ("GHZ", 6),
                        ("superposition", 0), ("unknown", 2)]:
            with self.subTest(name=name, n=n):
                self.assertIn("error", json.loads(server.run_circuit(name, n)))

    def test_missing_token(self):
        with patch.dict(os.environ, {}, clear=True):
            for result in (server.run_circuit("Bell", use_simulator=False),
                           server.get_job_status("example"), server.get_job_result("example")):
                self.assertIn("IBM_QUANTUM_TOKEN", json.loads(result)["error"])

    @patch("server.Sampler")
    @patch("server.generate_preset_pass_manager")
    @patch("server._get_service")
    def test_hardware_submission_is_transpiled(self, service, manager, sampler):
        backend = service.return_value.least_busy.return_value
        backend.name = "mock_backend"
        job = sampler.return_value.run.return_value
        job.job_id.return_value = "mock_job"
        result = json.loads(server.run_circuit("Bell", use_simulator=False))
        self.assertEqual(result["job_id"], "mock_job")
        service.return_value.least_busy.assert_called_once_with(
            operational=True, simulator=False, min_num_qubits=2)
        manager.assert_called_once_with(backend=backend, optimization_level=1)
        sampler.assert_called_once_with(mode=backend)
        sampler.return_value.run.assert_called_once_with(
            [manager.return_value.run.return_value], shots=1024)

    @patch("server._get_service")
    def test_job_status_and_result(self, get_service):
        job = get_service.return_value.job.return_value
        job.backend.return_value.name = "mock_backend"
        job.status.return_value = JobStatus.RUNNING
        self.assertEqual(json.loads(server.get_job_status("mock"))["status"], "RUNNING")
        self.assertEqual(json.loads(server.get_job_result("mock"))["status"], "RUNNING")
        job.result.assert_not_called()
        job.status.return_value = JobStatus.DONE
        job.result.return_value = [MagicMock()]
        job.result.return_value[0].data.meas.get_counts.return_value = {"00": 500, "11": 524}
        self.assertEqual(json.loads(server.get_job_result("mock"))["counts"], {"00": 500, "11": 524})
        job.status.return_value = "DONE"
        self.assertEqual(json.loads(server.get_job_status("mock"))["status"], "DONE")

    @patch("server._get_service", side_effect=RuntimeError("sensitive test token"))
    def test_runtime_error_redaction(self, service):
        self.assertNotIn("sensitive test token", server.get_job_status("mock"))


if __name__ == "__main__":
    unittest.main()
