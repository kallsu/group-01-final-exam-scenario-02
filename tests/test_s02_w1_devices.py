"""Unit tests for Workstream W1: S02 machine simulator and FactoryGateway."""

import json
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from configurations.factory_registry import (
    FACTORY_MACHINES,
    s02_client_id,
    s02_command_topic,
    s02_state_topic,
    s02_telemetry_topic,
)
from devices.factory_machine import FactoryMachineSimulator
from gateway.factory_gateway import FactoryGateway


class FactoryW1Tests(unittest.TestCase):
    def setUp(self):
        self.sim = FactoryMachineSimulator()

    def test_topics_and_client_id_conventions(self):
        self.assertEqual(FACTORY_MACHINES, ("MACHINE-01", "MACHINE-02"))
        self.assertEqual(s02_telemetry_topic("run01", "MACHINE-01"), "128-354/s02/run01/telemetry/MACHINE-01")
        self.assertEqual(s02_command_topic("run01", "MACHINE-02"), "128-354/s02/run01/command/MACHINE-02")
        self.assertEqual(s02_state_topic("run01", "MACHINE-01"), "128-354/s02/run01/state/MACHINE-01")
        self.assertEqual(s02_client_id("run01", "gateway"), "s02-run01-gateway")

    def test_all_four_manual_behaviours_and_command_correlation(self):
        cases = [
            ("s02-event-01", "machine_temperature", 85, "deg C", "start fan", "on", "temperature_deg_c", 82.0),
            ("s02-event-02", "vibration", 12, "mm/s", "slow machine", "slow", "speed_rpm", 60),
            ("s02-event-03", "machine_status", "fault", "enum", "activate alarm", "on", "fault_warning_visible", True),
            ("s02-event-04", "production_count", 100, "items", "stop conveyor", "stopped", "throughput_items_min", 0),
        ]
        for idx, (ev_id, field, val, unit, cmd, rep_state, eff_attr, eff_val) in enumerate(cases, start=1):
            accepted = self.sim.observe_telemetry({
                "event_id": ev_id,
                "run_id": "run-w1",
                "device_id": "MACHINE-01",
                "sensor_field": field,
                "value": val,
                "unit": unit,
            })
            self.assertTrue(accepted)
            cmd_id = f"cmd-{idx}"
            report = self.sim.apply_command({
                "event_id": cmd_id,
                "run_id": "run-w1",
                "device_id": "MACHINE-01",
                "command": cmd,
                "role": "operator",
            })
            self.assertEqual(report["command_event_id"], cmd_id)
            self.assertEqual(report["reported_state"], rep_state)
            self.assertEqual(self.sim.snapshot("run-w1", "MACHINE-01")[eff_attr], eff_val)

    def test_duplicate_telemetry_rejected_and_viewer_or_stale_command_denied(self):
        payload = {
            "event_id": "s02-failure-01",
            "run_id": "run-dup",
            "device_id": "MACHINE-01",
            "sensor_field": "machine_temperature",
            "value": 85,
            "unit": "deg C",
        }
        self.assertTrue(self.sim.observe_telemetry(payload))
        self.assertFalse(self.sim.observe_telemetry(payload))

        with self.assertRaises(PermissionError):
            self.sim.apply_command({
                "event_id": "cmd-viewer",
                "run_id": "run-dup",
                "device_id": "MACHINE-01",
                "command": "start fan",
                "role": "viewer",
            })

        with self.assertRaises(PermissionError):
            self.sim.apply_command({
                "event_id": "cmd-missing-role",
                "run_id": "run-dup",
                "device_id": "MACHINE-01",
                "command": "start fan",
            })

        with self.assertRaises(ValueError):
            self.sim.observe_telemetry({
                "event_id": "s02-nan-01",
                "run_id": "run-dup",
                "device_id": "MACHINE-01",
                "sensor_field": "machine_temperature",
                "value": float("nan"),
                "unit": "deg C",
            })

        self.sim.observe_telemetry({
            "event_id": "s02-stale-01",
            "run_id": "run-dup",
            "device_id": "MACHINE-01",
            "link_state": "stale",
            "maintenance_id": "M-01",
        })
        with self.assertRaises(RuntimeError):
            self.sim.apply_command({
                "event_id": "cmd-stale",
                "run_id": "run-dup",
                "device_id": "MACHINE-01",
                "command": "start fan",
                "role": "operator",
            })
        self.assertEqual(self.sim.snapshot("run-dup", "MACHINE-01")["maintenance_ids"], ["M-01"])

    def test_factory_gateway_publishes_separate_state_report(self):
        conn = Mock()
        factory = Mock(return_value=conn)
        gw = FactoryGateway(simulator=self.sim, connection_factory=factory)
        msg = SimpleNamespace(
            topic="128-354/s02/run-gw/command/MACHINE-01",
            payload=json.dumps({
                "event_id": "s02-command-01",
                "run_id": "run-gw",
                "device_id": "MACHINE-01",
                "command": "start fan",
                "role": "operator",
            }).encode("utf-8"),
            retain=False,
        )
        gw._on_message(None, msg)
        conn.client.publish.assert_called_once()
        topic, raw_body = conn.client.publish.call_args.args[:2]
        self.assertEqual(topic, "128-354/s02/run-gw/state/MACHINE-01")
        report = json.loads(raw_body)
        self.assertEqual(report["command_event_id"], "s02-command-01")
        self.assertEqual(report["reported_state"], "on")
        self.assertEqual(report["effect_value"], 82)


if __name__ == "__main__":
    unittest.main()
