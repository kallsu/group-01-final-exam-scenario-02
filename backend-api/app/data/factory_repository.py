"""Parameterised PostgreSQL repository for Scenario S02 Factory Management."""

from __future__ import annotations

import logging
import os
from pathlib import Path

import psycopg
from psycopg.rows import dict_row

from configurations.factory_registry import FACTORY_MACHINES


class FactoryRepository:
    def __init__(self, url: str | None = None) -> None:
        self.url = url or os.getenv("DATABASE_URL", "postgresql://telemetry:telemetry@postgres:5432/telemetry")
        self._local_read_outage = False

    def _connection(self):
        return psycopg.connect(self.url, row_factory=dict_row, connect_timeout=5)

    def ensure_schema(self) -> None:
        sql_path = Path(__file__).resolve().parents[3] / "database/factory_s02.sql"
        if not sql_path.is_file():
            sql_path = Path("/app/database/factory_s02.sql")
        with self._connection() as conn:
            conn.execute(sql_path.read_text(encoding="utf-8"))

    def set_read_outage(self, enabled: bool, run_id: str | None = None) -> dict:
        self._local_read_outage = bool(enabled)
        try:
            with self._connection() as conn:
                conn.execute(
                    """INSERT INTO factory_fault_flags (flag_name, enabled, target_run_id, updated_at)
                       VALUES ('sql_read_outage', %s, %s, now())
                       ON CONFLICT (flag_name) DO UPDATE
                       SET enabled = EXCLUDED.enabled, target_run_id = EXCLUDED.target_run_id, updated_at = now()""",
                    (bool(enabled), run_id),
                )
        except psycopg.Error:
            logging.warning("Updated in-memory read-outage flag while DB unavailable")
        return {"flag": "sql_read_outage", "enabled": bool(enabled), "run_id": run_id}

    def arm_write_fault(self, enabled: bool, run_id: str | None = None) -> dict:
        with self._connection() as conn:
            conn.execute(
                """INSERT INTO factory_fault_flags (flag_name, enabled, target_run_id, updated_at)
                   VALUES ('single_sql_write_fault', %s, %s, now())
                   ON CONFLICT (flag_name) DO UPDATE
                   SET enabled = EXCLUDED.enabled, target_run_id = EXCLUDED.target_run_id, updated_at = now()""",
                (bool(enabled), run_id),
            )
        return {"flag": "single_sql_write_fault", "enabled": bool(enabled), "run_id": run_id}

    def _check_read_outage(self, conn, run_id: str | None = None) -> None:
        if self._local_read_outage:
            raise psycopg.OperationalError("Simulated SQL read outage")
        row = conn.execute(
            "SELECT enabled, target_run_id FROM factory_fault_flags WHERE flag_name = 'sql_read_outage'"
        ).fetchone()
        if row and row["enabled"] and (row["target_run_id"] is None or run_id is None or row["target_run_id"] == run_id):
            raise psycopg.OperationalError("Simulated SQL read outage")

    def latest_run_id(self) -> str:
        with self._connection() as conn:
            self._check_read_outage(conn)
            row = conn.execute(
                "SELECT run_id FROM factory_telemetry_events ORDER BY received_at DESC LIMIT 1"
            ).fetchone()
            if row:
                return row["run_id"]
            row2 = conn.execute(
                "SELECT run_id FROM factory_machine_state ORDER BY updated_at DESC LIMIT 1"
            ).fetchone()
            return row2["run_id"] if row2 else (os.getenv("S02_RUN_ID") or "synthetic-run-01")

    def machines(self, run_id: str | None = None) -> tuple[str, list[dict]]:
        with self._connection() as conn:
            self._check_read_outage(conn, run_id)
            active_run = run_id or self.latest_run_id()
            for machine_id in FACTORY_MACHINES:
                conn.execute(
                    "INSERT INTO factory_machine_state (run_id, device_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                    (active_run, machine_id),
                )
            rows = conn.execute(
                """SELECT s.*,
                          COALESCE(
                              array_agg(m.maintenance_id ORDER BY m.recorded_at)
                              FILTER (WHERE m.maintenance_id IS NOT NULL),
                              '{}'
                          ) AS maintenance_ids
                   FROM factory_machine_state s
                   LEFT JOIN factory_maintenance_records m
                     ON m.run_id = s.run_id AND m.device_id = s.device_id
                   WHERE s.run_id = %s
                   GROUP BY s.run_id, s.device_id
                   ORDER BY s.device_id ASC""",
                (active_run,),
            ).fetchall()
            for item in rows:
                cmd = conn.execute(
                    """SELECT state_event_id, command_event_id, command, actuator_type,
                              reported_state, simulated_effect, effect_value, effect_unit, observed_at
                       FROM factory_command_events
                       WHERE run_id = %s AND device_id = %s
                       ORDER BY observed_at DESC LIMIT 1""",
                    (active_run, item["device_id"]),
                ).fetchone()
                item["latest_command_report"] = cmd
            return active_run, rows

    def machine_link_state(self, run_id: str, device_id: str) -> str:
        with self._connection() as conn:
            self._check_read_outage(conn, run_id)
            row = conn.execute(
                "SELECT link_state FROM factory_machine_state WHERE run_id = %s AND device_id = %s",
                (run_id, device_id),
            ).fetchone()
            return row["link_state"] if row else "online"

    def events(self, run_id: str | None = None, device_id: str | None = None, limit: int = 50) -> list[dict]:
        with self._connection() as conn:
            self._check_read_outage(conn, run_id)
            clauses, params = [], []
            if run_id:
                clauses.append("run_id = %s")
                params.append(run_id)
            if device_id:
                clauses.append("device_id = %s")
                params.append(device_id)
            where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
            params.append(limit)
            return conn.execute(
                f"""SELECT event_id, run_id, device_id, sensor_field, observed_at, received_at,
                           input_numeric, input_text, input_unit,
                           processed_value, processed_numeric, processed_unit,
                           status, rule_id, rule_triggered,
                           reported_state, simulated_effect, effect_numeric, effect_unit
                    FROM factory_telemetry_events{where}
                    ORDER BY received_at DESC, event_id DESC
                    LIMIT %s""",
                params,
            ).fetchall()

    def event_by_id(self, event_id: str) -> dict | None:
        with self._connection() as conn:
            self._check_read_outage(conn)
            raw_row = conn.execute(
                "SELECT event_id, run_id, device_id, topic, observed_at, received_at, raw_payload "
                "FROM factory_raw_events WHERE event_id = %s",
                (event_id,),
            ).fetchone()
            sql_row = conn.execute(
                """SELECT event_id, run_id, device_id, sensor_field, observed_at, received_at,
                          input_numeric, input_text, input_unit,
                          processed_value, processed_numeric, processed_unit,
                          status, rule_id, rule_triggered,
                          reported_state, simulated_effect, effect_numeric, effect_unit
                   FROM factory_telemetry_events WHERE event_id = %s""",
                (event_id,),
            ).fetchone()
            audits = conn.execute(
                "SELECT outcome, reason, occurred_at FROM factory_ingestion_audit WHERE event_id = %s ORDER BY audit_id ASC",
                (event_id,),
            ).fetchall()
            if raw_row is None and sql_row is None and not audits:
                return None
            return {"event_id": event_id, "raw": raw_row, "processed": sql_row, "audit": audits}

    def reset_run(self, run_id: str, seed: bool = True) -> dict:
        self._local_read_outage = False
        with self._connection() as conn:
            conn.execute(
                "UPDATE factory_fault_flags SET enabled = FALSE, updated_at = now() "
                "WHERE target_run_id IS NULL OR target_run_id = %s",
                (run_id,),
            )
            for table in (
                "factory_command_events",
                "factory_maintenance_records",
                "factory_telemetry_events",
                "factory_raw_events",
                "factory_ingestion_audit",
                "factory_machine_state",
            ):
                conn.execute(f"DELETE FROM {table} WHERE run_id = %s", (run_id,))
            if seed:
                for machine_id in FACTORY_MACHINES:
                    conn.execute(
                        "INSERT INTO factory_machine_state (run_id, device_id) VALUES (%s, %s) ON CONFLICT DO NOTHING",
                        (run_id, machine_id),
                    )
        return {"result": "reset", "run_id": run_id, "seeded": seed}
