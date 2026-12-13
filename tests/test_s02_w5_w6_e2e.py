"""End-to-end pipeline, CLI fixture preservation, and cost-fixture integrity checks (W5 & W6)."""

from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.insert(0, str(ROOT / "ingestion"))

from s02_cli import build_injection_payload, load_cases, resolve_fixture


class FactoryW5W6Tests(unittest.TestCase):
    def test_public_cost_fixtures_keep_elapsed_null(self):
        matrix = load_cases()
        by_id = {f["id"]: f for f in matrix["fixtures"]}
        for fid in ("S02-X30", "S02-X31"):
            self.assertIsNone(by_id[fid]["payload"]["elapsed_s"], f"{fid} elapsed_s must stay null in fixtures")
            self.assertIsNone(by_id[fid]["expected"]["processed_value"])

    def test_all_public_cases_resolve_and_preserve_event_and_device_ids(self):
        matrix = load_cases()
        for case in matrix["public_cases"]:
            fx = resolve_fixture(case["id"])
            fid, payload = build_injection_payload(case_id=case["id"], run_id="run-e2e-01")
            self.assertEqual(fid, fx["id"])
            self.assertEqual(payload["event_id"], fx["payload"]["event_id"])
            self.assertEqual(payload["run_id"], "run-e2e-01")
            self.assertIn(payload["device_id"], ("MACHINE-01", "MACHINE-02"))

    def test_fresh_id_option_generates_unique_event_ids_while_preserving_device(self):
        _, p1 = build_injection_payload(case_id="S02-C20", run_id="run-clean-1", fresh_id=True)
        _, p2 = build_injection_payload(case_id="S02-C20", run_id="run-clean-2", fresh_id=True)
        self.assertNotEqual(p1["event_id"], p2["event_id"])
        self.assertEqual(p1["device_id"], "MACHINE-01")
        self.assertEqual(p2["device_id"], "MACHINE-01")

    def test_f02_fresh_payload_strips_write_fault(self):
        fid, payload = build_injection_payload(case_id="S02-C24", run_id="run-f02", fresh_payload=True)
        self.assertEqual(fid, "S02-X24")
        self.assertEqual(payload["event_id"], "s02-failure-02-fresh")
        self.assertEqual(payload["run_id"], "run-f02")
        self.assertEqual(payload["device_id"], "MACHINE-01")
        self.assertNotIn("write_fault", payload)


if __name__ == "__main__":
    unittest.main()
