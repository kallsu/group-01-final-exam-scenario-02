"""Validate Scenario S02 telemetry and state payloads prior to raw persistence."""

from __future__ import annotations

from datetime import datetime, timezone
import math

FACTORY_MACHINES = ("MACHINE-01", "MACHINE-02")


def _parse_timestamp(raw_ts: object) -> datetime:
    if type(raw_ts) is int and raw_ts >= 0:
        return datetime.fromtimestamp(raw_ts, timezone.utc)
    if isinstance(raw_ts, str) and raw_ts.strip():
        text = raw_ts.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        dt = datetime.fromisoformat(text)
        return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)
    raise ValueError("timestamp must be an ISO-8601 UTC string or non-negative Unix integer")


def _finite_number(value: object, field_name: str) -> float:
    # Reject booleans explicitly because isinstance(True, int) is True in Python.
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError(f"Invalid numeric value for {field_name}")
    return float(value)


def _exact_int(value: object, field_name: str) -> int:
    if type(value) is not int:
        raise ValueError(f"Invalid integer value for {field_name}")
    return value


def validate_s02_telemetry(raw: object, default_run_id: str = "local", default_device_id: str | None = None) -> dict:
    """Return a normalised telemetry dict or raise ValueError before any raw/SQL write."""
    if not isinstance(raw, dict):
        raise ValueError("Payload must be a JSON object")

    event_id = raw.get("event_id")
    if not isinstance(event_id, str) or not event_id.strip():
        raise ValueError("event_id must be a non-empty string")

    run_id = raw.get("run_id") or default_run_id
    if not isinstance(run_id, str) or not run_id.strip():
        raise ValueError("run_id must be a non-empty string")

    device_id = raw.get("device_id") or raw.get("machine_id") or default_device_id
    if not isinstance(device_id, str) or device_id not in FACTORY_MACHINES:
        raise ValueError(f"Unsupported device_id: {device_id!r}")

    observed_at = _parse_timestamp(raw.get("timestamp"))
    sensor_field = raw.get("sensor_field")

    # Shape A: Explicit sensor_field + value (+ unit) used in S02-X01..X04, X20, X23..X26
    if sensor_field is not None:
        if not isinstance(sensor_field, str):
            raise ValueError("sensor_field must be a string")
        value = raw.get("value")
        unit = raw.get("unit")
        if sensor_field == "machine_temperature":
            num = _finite_number(value, "machine_temperature")
            return {
                "mode": "telemetry",
                "event_id": event_id.strip(),
                "run_id": run_id.strip(),
                "device_id": device_id,
                "sensor_field": "machine_temperature",
                "observed_at": observed_at,
                "input_numeric": num,
                "input_text": None,
                "input_unit": unit if isinstance(unit, str) and unit else "deg C",
                "raw": raw,
            }
        if sensor_field == "vibration":
            num = _finite_number(value, "vibration")
            return {
                "mode": "telemetry",
                "event_id": event_id.strip(),
                "run_id": run_id.strip(),
                "device_id": device_id,
                "sensor_field": "vibration",
                "observed_at": observed_at,
                "input_numeric": num,
                "input_text": None,
                "input_unit": unit if isinstance(unit, str) and unit else "mm/s",
                "raw": raw,
            }
        if sensor_field == "machine_status":
            if value not in ("normal", "fault"):
                raise ValueError("machine_status value must be 'normal' or 'fault'")
            return {
                "mode": "telemetry",
                "event_id": event_id.strip(),
                "run_id": run_id.strip(),
                "device_id": device_id,
                "sensor_field": "machine_status",
                "observed_at": observed_at,
                "input_numeric": None,
                "input_text": value,
                "input_unit": unit if isinstance(unit, str) and unit else "enum",
                "raw": raw,
            }
        if sensor_field == "production_count":
            count = _exact_int(value, "production_count")
            if count < 0:
                raise ValueError("production_count must be non-negative")
            return {
                "mode": "telemetry",
                "event_id": event_id.strip(),
                "run_id": run_id.strip(),
                "device_id": device_id,
                "sensor_field": "production_count",
                "observed_at": observed_at,
                "input_numeric": float(count),
                "input_text": None,
                "input_unit": unit if isinstance(unit, str) and unit else "items",
                "target_count": _exact_int(raw.get("target_count", 100), "target_count"),
                "raw": raw,
            }
        raise ValueError(f"Unsupported sensor_field: {sensor_field!r}")

    # Shape B: Direct typed rule fixtures used in S02-X05..X09
    if "temperature_deg_c" in raw:
        num = _finite_number(raw["temperature_deg_c"], "temperature_deg_c")
        return {
            "mode": "rule",
            "event_id": event_id.strip(),
            "run_id": run_id.strip(),
            "device_id": device_id,
            "sensor_field": "machine_temperature",
            "observed_at": observed_at,
            "input_numeric": num,
            "input_text": None,
            "input_unit": "deg C",
            "raw": raw,
        }
    if "vibration_mm_s" in raw:
        num = _finite_number(raw["vibration_mm_s"], "vibration_mm_s")
        return {
            "mode": "rule",
            "event_id": event_id.strip(),
            "run_id": run_id.strip(),
            "device_id": device_id,
            "sensor_field": "vibration",
            "observed_at": observed_at,
            "input_numeric": num,
            "input_text": None,
            "input_unit": "mm/s",
            "raw": raw,
        }
    if "machine_status" in raw:
        val = raw["machine_status"]
        if val not in ("normal", "fault"):
            raise ValueError("machine_status must be 'normal' or 'fault'")
        return {
            "mode": "rule",
            "event_id": event_id.strip(),
            "run_id": run_id.strip(),
            "device_id": device_id,
            "sensor_field": "machine_status",
            "observed_at": observed_at,
            "input_numeric": None,
            "input_text": val,
            "input_unit": "enum",
            "raw": raw,
        }
    if "production_count" in raw:
        count = _exact_int(raw["production_count"], "production_count")
        target = _exact_int(raw.get("target_count", 100), "target_count")
        if count < 0 or target <= 0:
            raise ValueError("production_count and target_count must be valid integers")
        return {
            "mode": "rule",
            "event_id": event_id.strip(),
            "run_id": run_id.strip(),
            "device_id": device_id,
            "sensor_field": "production_count",
            "observed_at": observed_at,
            "input_numeric": float(count),
            "input_text": None,
            "input_unit": "items",
            "target_count": target,
            "raw": raw,
        }
    if "link_state" in raw or "maintenance_id" in raw:
        link_state = raw.get("link_state", "stale")
        if link_state not in ("online", "stale"):
            raise ValueError("link_state must be 'online' or 'stale'")
        maint = raw.get("maintenance_id")
        if maint is not None and (not isinstance(maint, str) or not maint.strip()):
            raise ValueError("maintenance_id must be a non-empty string when provided")
        return {
            "mode": "rule",
            "event_id": event_id.strip(),
            "run_id": run_id.strip(),
            "device_id": device_id,
            "sensor_field": "link_maintenance",
            "observed_at": observed_at,
            "input_numeric": None,
            "input_text": link_state,
            "input_unit": "link_state",
            "maintenance_id": maint.strip() if isinstance(maint, str) else None,
            "link_state": link_state,
            "raw": raw,
        }

    # Covers S02-X21: missing typed numeric field and generic value "bad"
    raise ValueError("Missing typed numeric field and invalid numeric value")
