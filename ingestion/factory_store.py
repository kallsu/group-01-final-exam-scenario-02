"""Persist S02 raw and processed records, audit rejections/duplicates, and handle F-02 SQL write faults."""

from __future__ import annotations

from decimal import Decimal
import json
import logging

from psycopg.types.json import Jsonb

from factory_validator import FACTORY_MACHINES, validate_s02_telemetry

logger = logging.getLogger("ingestion.s02")

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS factory_raw_events (
    event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, device_id TEXT NOT NULL, topic TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL, received_at TIMESTAMPTZ NOT NULL DEFAULT now(), raw_payload JSONB NOT NULL
);
CREATE TABLE IF NOT EXISTS factory_telemetry_events (
    event_id TEXT PRIMARY KEY, run_id TEXT NOT NULL, device_id TEXT NOT NULL, sensor_field TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL, received_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    input_numeric NUMERIC, input_text TEXT, input_unit TEXT,
    processed_value TEXT NOT NULL, processed_numeric NUMERIC, processed_unit TEXT NOT NULL,
    status TEXT NOT NULL, rule_id TEXT, rule_triggered BOOLEAN NOT NULL DEFAULT FALSE,
    reported_state TEXT, simulated_effect TEXT, effect_numeric NUMERIC, effect_unit TEXT
);
CREATE TABLE IF NOT EXISTS factory_machine_state (
    run_id TEXT NOT NULL, device_id TEXT NOT NULL,
    temperature_deg_c NUMERIC NOT NULL DEFAULT 75, cooling_fan TEXT NOT NULL DEFAULT 'off',
    vibration_mm_s NUMERIC NOT NULL DEFAULT 4, machine_control TEXT NOT NULL DEFAULT 'normal',
    speed_rpm INTEGER NOT NULL DEFAULT 100, machine_status TEXT NOT NULL DEFAULT 'normal',
    warning_alarm TEXT NOT NULL DEFAULT 'off', fault_warning_visible BOOLEAN NOT NULL DEFAULT FALSE,
    production_count INTEGER NOT NULL DEFAULT 0, target_count INTEGER NOT NULL DEFAULT 100,
    conveyor_control TEXT NOT NULL DEFAULT 'running', throughput_items_min INTEGER NOT NULL DEFAULT 25,
    link_state TEXT NOT NULL DEFAULT 'online', stale_alert_visible BOOLEAN NOT NULL DEFAULT FALSE,
    last_event_id TEXT, last_command_id TEXT, last_simulated_effect TEXT,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now(), PRIMARY KEY (run_id, device_id)
);
CREATE TABLE IF NOT EXISTS factory_maintenance_records (
    record_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id TEXT NOT NULL, device_id TEXT NOT NULL, maintenance_id TEXT NOT NULL,
    source_event_id TEXT NOT NULL, link_state TEXT NOT NULL,
    recorded_at TIMESTAMPTZ NOT NULL DEFAULT now(), UNIQUE (run_id, device_id, maintenance_id)
);
CREATE TABLE IF NOT EXISTS factory_command_events (
    state_event_id TEXT PRIMARY KEY, command_event_id TEXT NOT NULL,
    run_id TEXT NOT NULL, device_id TEXT NOT NULL, command TEXT NOT NULL,
    actuator_type TEXT NOT NULL, reported_state TEXT NOT NULL,
    simulated_effect TEXT NOT NULL, effect_value TEXT NOT NULL, effect_unit TEXT NOT NULL,
    observed_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS factory_ingestion_audit (
    audit_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id TEXT NOT NULL, event_id TEXT, device_id TEXT,
    outcome TEXT NOT NULL CHECK (outcome IN ('accepted', 'rejected', 'duplicate', 'sql_write_failed', 'replayed')),
    reason TEXT, occurred_at TIMESTAMPTZ NOT NULL DEFAULT clock_timestamp()
);
CREATE TABLE IF NOT EXISTS factory_fault_flags (
    flag_name TEXT PRIMARY KEY, enabled BOOLEAN NOT NULL DEFAULT FALSE,
    target_run_id TEXT, updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
"""


def _default_evaluate(validated: dict) -> dict:
    """Fallback projection used until W3 factory_rules.py is present, or delegated to W3."""
    try:
        from factory_rules import evaluate_factory_event
        return evaluate_factory_event(validated)
    except ImportError:
        num = validated["input_numeric"]
        txt = validated["input_text"]
        val_str = str(int(num)) if num is not None and float(num).is_integer() else (str(num) if num is not None else str(txt))
        return {
            "processed_value": val_str,
            "processed_numeric": Decimal(str(num)) if num is not None else None,
            "processed_unit": validated["input_unit"],
            "status": "accepted",
            "rule_id": None,
            "rule_triggered": False,
            "reported_state": None,
            "simulated_effect": None,
            "effect_numeric": None,
            "effect_unit": None,
            "state_updates": {},
            "maintenance_id": validated.get("maintenance_id"),
        }


class FactoryStore:
    """Manage durable raw acceptance, processed SQL rows, deduplication, and F-02 write-fault boundary."""

    def __init__(self, pool) -> None:
        self.pool = pool
        self._single_write_fault_armed = False

    def ensure_schema(self) -> None:
        with self.pool.connection() as conn:
            conn.execute(SCHEMA_SQL)

    def arm_single_write_fault(self) -> None:
        self._single_write_fault_armed = True

    def record_audit(self, run_id: str, event_id: str | None, device_id: str | None, outcome: str, reason: str | None = None) -> None:
        logger.info("S02 audit run_id=%s event_id=%s outcome=%s reason=%s", run_id, event_id, outcome, reason)
        with self.pool.connection() as conn:
            conn.execute(
                "INSERT INTO factory_ingestion_audit (run_id, event_id, device_id, outcome, reason) VALUES (%s,%s,%s,%s,%s)",
                (run_id, event_id, device_id, outcome, reason),
            )

    def _consume_write_fault(self, raw_payload: dict, run_id: str) -> bool:
        if raw_payload.get("write_fault") == "single_injected_sql_write_error":
            return True
        if self._single_write_fault_armed:
            self._single_write_fault_armed = False
            return True
        with self.pool.connection() as conn:
            row = conn.execute(
                "UPDATE factory_fault_flags SET enabled = FALSE, updated_at = now() "
                "WHERE flag_name = 'single_sql_write_fault' AND enabled = TRUE "
                "AND (target_run_id IS NULL OR target_run_id = %s) RETURNING flag_name",
                (run_id,),
            ).fetchone()
            return row is not None

    def ingest_telemetry(self, topic: str, raw_payload: object, default_run_id: str = "local", default_device_id: str | None = None) -> dict:
        event_id = raw_payload.get("event_id") if isinstance(raw_payload, dict) else None
        run_id = (raw_payload.get("run_id") if isinstance(raw_payload, dict) else None) or default_run_id
        device_id = (raw_payload.get("device_id") if isinstance(raw_payload, dict) else None) or default_device_id

        try:
            validated = validate_s02_telemetry(raw_payload, default_run_id=run_id, default_device_id=device_id)
        except ValueError as exc:
            self.record_audit(str(run_id), str(event_id) if event_id else None, str(device_id) if device_id else None, "rejected", str(exc))
            return {"status": "rejected", "reason": str(exc)}

        ev_id = validated["event_id"]
        r_id = validated["run_id"]
        d_id = validated["device_id"]

        # Boundary 1: Raw event store commit (deduplicated by PRIMARY KEY event_id)
        with self.pool.connection() as conn:
            res = conn.execute(
                "INSERT INTO factory_raw_events (event_id, run_id, device_id, topic, observed_at, raw_payload) "
                "VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT (event_id) DO NOTHING",
                (ev_id, r_id, d_id, topic, validated["observed_at"], Jsonb(validated["raw"])),
            )
            if res.rowcount == 0:
                self.record_audit(r_id, ev_id, d_id, "duplicate", "Duplicate event_id suppressed at raw boundary")
                return {"status": "duplicate", "event_id": ev_id}

        # F-02 Injection Point: Raw row is already committed; force processed SQL write failure if triggered
        if self._consume_write_fault(validated["raw"], r_id):
            self.record_audit(r_id, ev_id, d_id, "sql_write_failed", "Injected single SQL write failure after raw commit")
            return {"status": "sql_write_failed", "event_id": ev_id}

        # Boundary 2: Processed SQL row + machine state + maintenance retention commit
        evaluated = _default_evaluate(validated)
        self._write_processed(validated, evaluated)
        self.record_audit(r_id, ev_id, d_id, "accepted", evaluated.get("rule_id"))
        return {"status": "accepted", "event_id": ev_id, "evaluated": evaluated}

    def _write_processed(self, validated: dict, evaluated: dict) -> None:
        ev_id = validated["event_id"]
        r_id = validated["run_id"]
        d_id = validated["device_id"]
        in_num = Decimal(str(validated["input_numeric"])) if validated["input_numeric"] is not None else None
        eff_num = Decimal(str(evaluated["effect_numeric"])) if evaluated.get("effect_numeric") is not None else None

        with self.pool.connection() as conn:
            for machine_id in FACTORY_MACHINES:
                conn.execute(
                    "INSERT INTO factory_machine_state (run_id, device_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                    (r_id, machine_id),
                )
            conn.execute(
                """INSERT INTO factory_telemetry_events (
                    event_id, run_id, device_id, sensor_field, observed_at,
                    input_numeric, input_text, input_unit,
                    processed_value, processed_numeric, processed_unit,
                    status, rule_id, rule_triggered, reported_state, simulated_effect, effect_numeric, effect_unit
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (event_id) DO NOTHING""",
                (
                    ev_id, r_id, d_id, validated["sensor_field"], validated["observed_at"],
                    in_num, validated["input_text"], validated["input_unit"],
                    evaluated["processed_value"], evaluated["processed_numeric"], evaluated["processed_unit"],
                    evaluated["status"], evaluated.get("rule_id"), bool(evaluated.get("rule_triggered", False)),
                    evaluated.get("reported_state"), evaluated.get("simulated_effect"), eff_num, evaluated.get("effect_unit"),
                ),
            )
            updates = dict(evaluated.get("state_updates") or {})
            updates["last_event_id"] = ev_id
            if evaluated.get("simulated_effect"):
                updates["last_simulated_effect"] = evaluated["simulated_effect"]
            allowed_cols = {
                "temperature_deg_c", "cooling_fan", "vibration_mm_s", "machine_control", "speed_rpm",
                "machine_status", "warning_alarm", "fault_warning_visible", "production_count", "target_count",
                "conveyor_control", "throughput_items_min", "link_state", "stale_alert_visible",
                "last_event_id", "last_simulated_effect",
            }
            assignments = [f"{col} = %s" for col in updates if col in allowed_cols]
            params = [updates[col] for col in updates if col in allowed_cols]
            if assignments:
                assignments.append("updated_at = now()")
                params.extend([r_id, d_id])
                conn.execute(
                    f"UPDATE factory_machine_state SET {', '.join(assignments)} WHERE run_id = %s AND device_id = %s",
                    params,
                )
            maint_id = evaluated.get("maintenance_id")
            if maint_id:
                conn.execute(
                    """INSERT INTO factory_maintenance_records
                       (run_id, device_id, maintenance_id, source_event_id, link_state)
                       VALUES (%s,%s,%s,%s,%s)
                       ON CONFLICT (run_id, device_id, maintenance_id) DO NOTHING""",
                    (r_id, d_id, maint_id, ev_id, validated.get("link_state", "stale")),
                )

    def replay_raw_event(self, event_id: str) -> dict:
        """Explicit documented replay of a raw-only event missed during F-02."""
        with self.pool.connection() as conn:
            raw_row = conn.execute(
                "SELECT event_id, run_id, device_id, raw_payload FROM factory_raw_events WHERE event_id = %s",
                (event_id,),
            ).fetchone()
            if raw_row is None:
                raise ValueError(f"Raw event {event_id!r} not found")
            existing = conn.execute(
                "SELECT 1 FROM factory_telemetry_events WHERE event_id = %s",
                (event_id,),
            ).fetchone()
            if existing is not None:
                return {"status": "already_present", "event_id": event_id}

        payload = dict(raw_row[3]) if isinstance(raw_row[3], dict) else json.loads(raw_row[3])
        payload.pop("write_fault", None)
        validated = validate_s02_telemetry(payload, default_run_id=raw_row[1], default_device_id=raw_row[2])
        evaluated = _default_evaluate(validated)
        self._write_processed(validated, evaluated)
        self.record_audit(validated["run_id"], event_id, validated["device_id"], "replayed", "Explicit replay from factory_raw_events")
        return {"status": "replayed", "event_id": event_id}

    def record_state_report(self, report: dict) -> None:
        """Persist device state report from 128-354/s02/{run_id}/state/{device_id}."""
        if not isinstance(report, dict):
            return
        state_event_id = str(report.get("event_id") or "")
        command_event_id = str(report.get("command_event_id") or "")
        run_id = str(report.get("run_id") or "local")
        device_id = str(report.get("device_id") or "")
        command = str(report.get("command") or "")
        if not state_event_id or not command_event_id or device_id not in FACTORY_MACHINES:
            return

        with self.pool.connection() as conn:
            for machine_id in FACTORY_MACHINES:
                conn.execute(
                    "INSERT INTO factory_machine_state (run_id, device_id) VALUES (%s,%s) ON CONFLICT DO NOTHING",
                    (run_id, machine_id),
                )
            conn.execute(
                """INSERT INTO factory_command_events (
                    state_event_id, command_event_id, run_id, device_id, command,
                    actuator_type, reported_state, simulated_effect, effect_value, effect_unit
                ) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT (state_event_id) DO NOTHING""",
                (
                    state_event_id, command_event_id, run_id, device_id, command,
                    str(report.get("actuator_type", "")), str(report.get("reported_state", "")),
                    str(report.get("simulated_effect", "")), str(report.get("effect_value", "")),
                    str(report.get("effect_unit", "")),
                ),
            )
            if command == "start fan":
                conn.execute(
                    "UPDATE factory_machine_state SET cooling_fan = %s, temperature_deg_c = 82, "
                    "last_command_id = %s, last_simulated_effect = %s, updated_at = now() WHERE run_id = %s AND device_id = %s",
                    (report.get("reported_state", "on"), command_event_id, report.get("simulated_effect"), run_id, device_id),
                )
            elif command == "slow machine":
                conn.execute(
                    "UPDATE factory_machine_state SET machine_control = %s, speed_rpm = 60, "
                    "last_command_id = %s, last_simulated_effect = %s, updated_at = now() WHERE run_id = %s AND device_id = %s",
                    (report.get("reported_state", "slow"), command_event_id, report.get("simulated_effect"), run_id, device_id),
                )
            elif command == "activate alarm":
                conn.execute(
                    "UPDATE factory_machine_state SET warning_alarm = %s, fault_warning_visible = TRUE, "
                    "last_command_id = %s, last_simulated_effect = %s, updated_at = now() WHERE run_id = %s AND device_id = %s",
                    (report.get("reported_state", "on"), command_event_id, report.get("simulated_effect"), run_id, device_id),
                )
            elif command == "stop conveyor":
                conn.execute(
                    "UPDATE factory_machine_state SET conveyor_control = %s, throughput_items_min = 0, "
                    "last_command_id = %s, last_simulated_effect = %s, updated_at = now() WHERE run_id = %s AND device_id = %s",
                    (report.get("reported_state", "stopped"), command_event_id, report.get("simulated_effect"), run_id, device_id),
                )
