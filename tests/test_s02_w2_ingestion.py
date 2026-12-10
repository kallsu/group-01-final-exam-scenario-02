"""Unit tests for Workstream W2: S02 validation, deduplication, and F-02 SQL write failure."""

from contextlib import contextmanager
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "ingestion"))

from factory_store import FactoryStore
from factory_validator import validate_s02_telemetry


class FakeCursor:
    def __init__(self, rowcount=1, row=None):
        self.rowcount = rowcount
        self._row = row

    def fetchone(self):
        return self._row


class FakePool:
    """In-memory fake PostgreSQL pool modelling factory_raw_events and factory_telemetry_events."""

    def __init__(self):
        self.raw = {}
        self.sql = {}
        self.audit = []
        self.fault_flag = False

    @contextmanager
    def connection(self):
        yield self

    def execute(self, statement, params=()):
        text = " ".join(statement.split())
        if text.startswith("INSERT INTO factory_ingestion_audit"):
            self.audit.append(params)
            return FakeCursor(1)
        if text.startswith("INSERT INTO factory_raw_events"):
            ev_id = params[0]
            if ev_id in self.raw:
                return FakeCursor(0)
            self.raw[ev_id] = (ev_id, params[1], params[2], params[5].obj)
            return FakeCursor(1)
        if text.startswith("UPDATE factory_fault_flags"):
            if self.fault_flag:
                self.fault_flag = False
                return FakeCursor(1, ("single_sql_write_fault",))
            return FakeCursor(0, None)
        if text.startswith("INSERT INTO factory_telemetry_events"):
            ev_id = params[0]
            self.sql[ev_id] = params
            return FakeCursor(1)
        if text.startswith("SELECT event_id, run_id, device_id, raw_payload FROM factory_raw_events"):
            row = self.raw.get(params[0])
            return FakeCursor(1 if row else 0, row)
        if text.startswith("SELECT 1 FROM factory_telemetry_events"):
            row = (1,) if params[0] in self.sql else None
            return FakeCursor(1 if row else 0, row)
        return FakeCursor(1)


class FactoryW2Tests(unittest.TestCase):
    def setUp(self):
        self.pool = FakePool()
        self.store = FactoryStore(self.pool)

    def test_ac12_malformed_and_ac15_invalid_numeric_rejected_without_persistence(self):
        bad_missing_field = {
            "event_id": "s02-bad-01",
            "run_id": "run-w2",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:02:00Z",
            "value": "bad",
            "unit": "scenario-unit",
        }
        res1 = self.store.ingest_telemetry("128-354/s02/run-w2/telemetry/MACHINE-01", bad_missing_field)
        self.assertEqual(res1["status"], "rejected")
        self.assertNotIn("s02-bad-01", self.pool.raw)
        self.assertNotIn("s02-bad-01", self.pool.sql)

        invalid_num = {
            "event_id": "s02-failure-03",
            "run_id": "run-w2",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:13:00Z",
            "sensor_field": "machine_temperature",
            "value": "invalid",
            "unit": "deg C",
        }
        res2 = self.store.ingest_telemetry("128-354/s02/run-w2/telemetry/MACHINE-01", invalid_num)
        self.assertEqual(res2["status"], "rejected")
        self.assertNotIn("s02-failure-03", self.pool.raw)
        self.assertNotIn("s02-failure-03", self.pool.sql)

    def test_ac13_duplicate_delivery_stores_once(self):
        payload = {
            "event_id": "s02-failure-01",
            "run_id": "run-w2",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:11:00Z",
            "sensor_field": "machine_temperature",
            "value": 85,
            "unit": "deg C",
        }
        first = self.store.ingest_telemetry("128-354/s02/run-w2/telemetry/MACHINE-01", payload)
        second = self.store.ingest_telemetry("128-354/s02/run-w2/telemetry/MACHINE-01", payload)
        self.assertEqual(first["status"], "accepted")
        self.assertEqual(second["status"], "duplicate")
        self.assertEqual(len(self.pool.raw), 1)
        self.assertEqual(len(self.pool.sql), 1)

    def test_ac14_f02_sql_write_failure_retains_raw_only_and_recovers_for_fresh_and_explicit_replay(self):
        failed_payload = {
            "event_id": "s02-failure-02",
            "run_id": "run-w2",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:12:00Z",
            "sensor_field": "machine_temperature",
            "value": 85,
            "unit": "deg C",
            "write_fault": "single_injected_sql_write_error",
        }
        res_fail = self.store.ingest_telemetry("128-354/s02/run-w2/telemetry/MACHINE-01", failed_payload)
        self.assertEqual(res_fail["status"], "sql_write_failed")
        self.assertIn("s02-failure-02", self.pool.raw)
        self.assertNotIn("s02-failure-02", self.pool.sql)

        fresh_payload = {
            "event_id": "s02-failure-02-fresh",
            "run_id": "run-w2",
            "device_id": "MACHINE-01",
            "timestamp": "2026-11-25T12:24:01Z",
            "sensor_field": "machine_temperature",
            "value": 85,
            "unit": "deg C",
        }
        res_fresh = self.store.ingest_telemetry("128-354/s02/run-w2/telemetry/MACHINE-01", fresh_payload)
        self.assertEqual(res_fresh["status"], "accepted")
        self.assertIn("s02-failure-02-fresh", self.pool.raw)
        self.assertIn("s02-failure-02-fresh", self.pool.sql)
        # Still missed until explicit replay is run:
        self.assertNotIn("s02-failure-02", self.pool.sql)

        replay = self.store.replay_raw_event("s02-failure-02")
        self.assertEqual(replay["status"], "replayed")
        self.assertIn("s02-failure-02", self.pool.sql)

    def test_boolean_rejected_for_numeric_sensor(self):
        with self.assertRaises(ValueError):
            validate_s02_telemetry({
                "event_id": "bool-bad",
                "run_id": "run-w2",
                "device_id": "MACHINE-01",
                "timestamp": "2026-11-25T12:00:00Z",
                "sensor_field": "vibration",
                "value": True,
                "unit": "mm/s",
            })


if __name__ == "__main__":
    unittest.main()
