"""Unit tests for Workstream W4: S02 FastAPI routes, RBAC, stale-link denial, and F-04 503 outage."""

from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

import psycopg

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend-api"))

from fastapi.testclient import TestClient
from app.application import Application
from app.services.factory_service import FactoryService


class FakeFactoryRepo:
    def __init__(self):
        self.outage = False
        self.link = "online"
        self.events_data = [{
            "event_id": "s02-trace-01",
            "run_id": "run-w4",
            "device_id": "MACHINE-01",
            "sensor_field": "machine_temperature",
            "input_numeric": 85,
            "input_text": None,
            "input_unit": "deg C",
            "processed_value": "85",
            "processed_unit": "deg C",
            "status": "high_temperature",
            "observed_at": "2026-11-25T12:01:00Z",
        }]

    def ensure_schema(self):
        pass

    def latest_run_id(self):
        if self.outage:
            raise psycopg.OperationalError("Simulated SQL read outage")
        return "run-w4"

    def machines(self, run_id=None):
        if self.outage:
            raise psycopg.OperationalError("Simulated SQL read outage")
        return run_id or "run-w4", [{
            "run_id": run_id or "run-w4",
            "device_id": "MACHINE-01",
            "link_state": self.link,
            "maintenance_ids": ["M-01"] if self.link == "stale" else [],
            "temperature_deg_c": 85,
            "cooling_fan": "off",
        }]

    def machine_link_state(self, run_id, device_id):
        if self.outage:
            raise psycopg.OperationalError("Simulated SQL read outage")
        return self.link

    def events(self, run_id=None, device_id=None, limit=50):
        if self.outage:
            raise psycopg.OperationalError("Simulated SQL read outage")
        return list(self.events_data)

    def event_by_id(self, event_id):
        if self.outage:
            raise psycopg.OperationalError("Simulated SQL read outage")
        for item in self.events_data:
            if item["event_id"] == event_id:
                return {"event_id": event_id, "raw": {"event_id": event_id}, "processed": item, "audit": []}
        return None

    def set_read_outage(self, enabled, run_id=None):
        self.outage = bool(enabled)
        return {"flag": "sql_read_outage", "enabled": self.outage, "run_id": run_id}


class FakeFactoryTransport:
    def __init__(self):
        self.connected = True
        self.published = []

    def start(self):
        pass

    def stop(self):
        pass

    def publish_command(self, run_id, device_id, payload, timeout=2.0):
        self.published.append((run_id, device_id, payload))
        return True


class FactoryW4Tests(unittest.TestCase):
    def setUp(self):
        self.repo = FakeFactoryRepo()
        self.transport = FakeFactoryTransport()
        self.service = FactoryService(self.repo, self.transport)
        self.client = TestClient(Application(repository=Mock(), factory_service=self.service).app)

    def test_ac11_operator_command_accepted_while_viewer_denied_before_mqtt_publish(self):
        denied = self.client.post(
            "/api/v1/s02/commands",
            headers={"X-S02-Role": "viewer"},
            json={"device_id": "MACHINE-01", "command": "start fan", "run_id": "run-w4"},
        )
        self.assertEqual(denied.status_code, 403)
        self.assertEqual(self.transport.published, [])

        ok = self.client.post(
            "/api/v1/s02/commands",
            headers={"X-S02-Role": "operator"},
            json={"event_id": "s02-command-01", "device_id": "MACHINE-01", "command": "start fan", "run_id": "run-w4"},
        )
        self.assertEqual(ok.status_code, 202)
        self.assertEqual(ok.json()["command_event_id"], "s02-command-01")
        self.assertEqual(len(self.transport.published), 1)

    def test_ac10_stale_link_denies_operator_command_before_mqtt_publish(self):
        self.repo.link = "stale"
        res = self.client.post(
            "/api/v1/s02/commands",
            headers={"X-S02-Role": "operator"},
            json={"device_id": "MACHINE-01", "command": "start fan", "run_id": "run-w4"},
        )
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json()["error"]["code"], "stale_link_denied")
        self.assertEqual(self.transport.published, [])

    def test_ac16_f04_sql_read_outage_returns_safe_503_and_recovers(self):
        pre = self.client.get("/api/v1/s02/events/s02-trace-01")
        self.assertEqual(pre.status_code, 200)
        self.assertEqual(pre.json()["processed"]["processed_value"], "85")

        self.client.post(
            "/api/v1/s02/faults",
            headers={"X-S02-Role": "operator"},
            json={"fault": "sql_read_outage", "enabled": True},
        )
        during = self.client.get("/api/v1/s02/events/s02-trace-01")
        self.assertEqual(during.status_code, 503)
        body = during.json()
        self.assertEqual(body, {"error": {"code": "service_unavailable", "message": "Telemetry data is temporarily unavailable."}})
        self.assertNotIn("postgresql://", str(body))
        self.assertNotIn("Simulated", str(body))

        self.client.post(
            "/api/v1/s02/faults",
            headers={"X-S02-Role": "operator"},
            json={"fault": "sql_read_outage", "enabled": False},
        )
        post = self.client.get("/api/v1/s02/events/s02-trace-01")
        self.assertEqual(post.status_code, 200)
        self.assertEqual(post.json()["event_id"], "s02-trace-01")

    def test_reset_and_faults_fail_closed_for_viewer_and_missing_role(self):
        for path, body in (
            ("/api/v1/s02/reset", {"run_id": "run-w4"}),
            ("/api/v1/s02/faults", {"fault": "sql_read_outage", "enabled": True}),
        ):
            missing = self.client.post(path, json=body)
            self.assertEqual(missing.status_code, 403)
            self.assertEqual(missing.json()["error"]["code"], "forbidden_role")

            viewer = self.client.post(path, headers={"X-S02-Role": "viewer"}, json=body)
            self.assertEqual(viewer.status_code, 403)
            self.assertEqual(viewer.json()["error"]["code"], "forbidden_role")

    def test_390px_responsive_markup_and_css_present(self):
        html = (Path(__file__).resolve().parents[1] / "frontend-web/index.html").read_text(encoding="utf-8")
        css = (Path(__file__).resolve().parents[1] / "frontend-web/assets/styles/main.css").read_text(encoding="utf-8")
        self.assertIn('id="factory-s02"', html)
        self.assertIn('/scripts/factory.js', html)
        self.assertIn("@media(max-width:420px)", css)


if __name__ == "__main__":
    unittest.main()
