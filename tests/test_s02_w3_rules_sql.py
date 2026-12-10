"""Unit tests for Workstream W3: deterministic rules S02-G01..G05, boundaries, and F-03."""

from contextlib import contextmanager
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingestion"))

from factory_rules import evaluate_factory_event
from factory_store import FactoryStore
from factory_validator import validate_s02_telemetry


class RetentionPool:
    """In-memory pool tracking maintenance retention across consecutive stale events."""

    def __init__(self):
        self.raw = {}
        self.sql = {}
        self.maintenance = set()
        self.audit = []

    @contextmanager
    def connection(self):
        yield self

    def execute(self, statement, params=()):
        text = " ".join(statement.split())

        class Cur:
            rowcount = 1
            def fetchone(self_inner):
                return None

        if text.startswith("INSERT INTO factory_raw_events"):
            if params[0] in self.raw:
                c = Cur()
                c.rowcount = 0
                return c
            self.raw[params[0]] = params
        elif text.startswith("INSERT INTO factory_telemetry_events"):
            self.sql[params[0]] = params
        elif text.startswith("INSERT INTO factory_maintenance_records"):
            self.maintenance.add((params[0], params[1], params[2]))
        elif text.startswith("INSERT INTO factory_ingestion_audit"):
            self.audit.append(params)
        return Cur()


class FactoryW3Tests(unittest.TestCase):
    def _eval(self, payload: dict) -> tuple[dict, dict]:
        base = {
            "event_id": "ev-test",
            "run_id": "run-w3",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:05:00Z",
            **payload,
        }
        validated = validate_s02_telemetry(base)
        return validated, evaluate_factory_event(validated)

    def test_ac04_temperature_rule_and_80c_boundary_and_input_separation(self):
        validated_hot, hot = self._eval({"temperature_deg_c": 85})
        self.assertEqual(validated_hot["input_numeric"], 85.0)
        self.assertEqual(hot["rule_id"], "S02-G01")
        self.assertTrue(hot["rule_triggered"])
        self.assertEqual(hot["processed_value"], "fan on; temperature falls 85 to 82 deg C")
        self.assertEqual(hot["reported_state"], "on")
        self.assertEqual(hot["effect_numeric"], 82)

        _, boundary = self._eval({"temperature_deg_c": 80})
        self.assertFalse(boundary["rule_triggered"])
        self.assertEqual(boundary["reported_state"], "off")
        self.assertEqual(boundary["status"], "normal")

    def test_ac05_vibration_rule_and_10mms_boundary(self):
        _, high = self._eval({"vibration_mm_s": 12})
        self.assertEqual(high["rule_id"], "S02-G02")
        self.assertTrue(high["rule_triggered"])
        self.assertEqual(high["processed_value"], "machine reports slow; speed falls 100 to 60 rpm")
        self.assertEqual(high["effect_numeric"], 60)

        _, boundary = self._eval({"vibration_mm_s": 10})
        self.assertFalse(boundary["rule_triggered"])
        self.assertEqual(boundary["reported_state"], "normal")
        self.assertEqual(boundary["effect_numeric"], 100)

    def test_ac08_fault_rule_vs_normal_status(self):
        _, fault = self._eval({"machine_status": "fault"})
        self.assertEqual(fault["rule_id"], "S02-G03")
        self.assertTrue(fault["rule_triggered"])
        self.assertEqual(fault["processed_value"], "alarm on and fault warning visible")
        self.assertTrue(fault["state_updates"]["fault_warning_visible"])

        _, normal = self._eval({"machine_status": "normal"})
        self.assertFalse(normal["rule_triggered"])
        self.assertFalse(normal["state_updates"]["fault_warning_visible"])

    def test_ac09_batch_stop_at_100_and_continues_at_99(self):
        _, done = self._eval({"production_count": 100, "target_count": 100})
        self.assertEqual(done["rule_id"], "S02-G04")
        self.assertTrue(done["rule_triggered"])
        self.assertEqual(done["processed_value"], "conveyor stopped; throughput 0 items/min")
        self.assertEqual(done["effect_numeric"], 0)

        _, running = self._eval({"production_count": 99, "target_count": 100})
        self.assertFalse(running["rule_triggered"])
        self.assertEqual(running["reported_state"], "running")
        self.assertEqual(running["effect_numeric"], 25)

    def test_ac10_maintenance_m01_retained_across_later_stale_observation(self):
        pool = RetentionPool()
        store = FactoryStore(pool)
        res1 = store.ingest_telemetry("128-354/s02/run-w3/telemetry/MACHINE-01", {
            "event_id": "s02-rule-09",
            "run_id": "run-w3",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:09:00Z",
            "maintenance_id": "M-01",
            "machine_id": "MACHINE-01",
            "link_state": "stale",
        })
        self.assertEqual(res1["evaluated"]["processed_value"], "M-01 recorded; stale alert shown and remote control denied")
        self.assertIn(("run-w3", "MACHINE-01", "M-01"), pool.maintenance)

        # Later stale-link observation without maintenance_id must retain M-01
        store.ingest_telemetry("128-354/s02/run-w3/telemetry/MACHINE-01", {
            "event_id": "s02-rule-09-later",
            "run_id": "run-w3",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:10:00Z",
            "link_state": "stale",
        })
        self.assertIn(("run-w3", "MACHINE-01", "M-01"), pool.maintenance)

    def test_f03_ac15_invalid_numeric_temperature_records_reason_and_zero_rows(self):
        pool = RetentionPool()
        store = FactoryStore(pool)
        res = store.ingest_telemetry("128-354/s02/run-w3/telemetry/MACHINE-01", {
            "event_id": "s02-failure-03",
            "run_id": "run-w3",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:13:00Z",
            "failure": "invalid telemetry",
            "value": "invalid",
            "unit": "deg C",
            "sensor_field": "machine_temperature",
        })
        self.assertEqual(res["status"], "rejected")
        self.assertIn("machine_temperature", res["reason"])
        self.assertEqual(len(pool.raw), 0)
        self.assertEqual(len(pool.sql), 0)
        self.assertEqual(pool.audit[-1][3], "rejected")


if __name__ == "__main__":
    unittest.main()
