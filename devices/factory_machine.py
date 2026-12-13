"""Simulated machine twin for MACHINE-01 and MACHINE-02 (Scenario S02)."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
import math
from threading import RLock
from uuid import uuid4

from configurations.factory_registry import (
    AUTHORISED_CONTROL_ROLES,
    COMMAND_SPECS,
    FACTORY_MACHINES,
    validate_machine_id,
    validate_run_id,
)


def _is_finite_number(value: object) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


@dataclass
class MachineTwinState:
    device_id: str
    temperature_deg_c: float = 75.0
    cooling_fan: str = "off"
    vibration_mm_s: float = 4.0
    machine_control: str = "normal"
    speed_rpm: int = 100
    machine_status: str = "normal"
    warning_alarm: str = "off"
    fault_warning_visible: bool = False
    production_count: int = 0
    target_count: int = 100
    conveyor_control: str = "running"
    throughput_items_min: int = 25
    link_state: str = "online"
    maintenance_ids: list[str] = field(default_factory=list)
    last_event_id: str | None = None
    last_command_id: str | None = None


class FactoryMachineSimulator:
    """Manage per-(run_id, device_id) simulated machine state and command effects."""

    def __init__(self, utcnow=lambda: datetime.now(timezone.utc)) -> None:
        self._utcnow = utcnow
        self._lock = RLock()
        self._machines: dict[tuple[str, str], MachineTwinState] = {}
        self._seen_events: dict[str, set[str]] = {}

    def _get_or_create(self, run_id: str, device_id: str) -> MachineTwinState:
        clean_run = validate_run_id(run_id)
        clean_device = validate_machine_id(device_id)
        key = (clean_run, clean_device)
        if key not in self._machines:
            for machine_id in FACTORY_MACHINES:
                self._machines.setdefault((clean_run, machine_id), MachineTwinState(device_id=machine_id))
        return self._machines[key]

    def snapshot(self, run_id: str, device_id: str) -> dict:
        with self._lock:
            state = self._get_or_create(run_id, device_id)
            return {
                "device_id": state.device_id,
                "temperature_deg_c": state.temperature_deg_c,
                "cooling_fan": state.cooling_fan,
                "vibration_mm_s": state.vibration_mm_s,
                "machine_control": state.machine_control,
                "speed_rpm": state.speed_rpm,
                "machine_status": state.machine_status,
                "warning_alarm": state.warning_alarm,
                "fault_warning_visible": state.fault_warning_visible,
                "production_count": state.production_count,
                "target_count": state.target_count,
                "conveyor_control": state.conveyor_control,
                "throughput_items_min": state.throughput_items_min,
                "link_state": state.link_state,
                "maintenance_ids": list(state.maintenance_ids),
                "last_event_id": state.last_event_id,
                "last_command_id": state.last_command_id,
            }

    def reset_run(self, run_id: str) -> None:
        clean_run = validate_run_id(run_id)
        with self._lock:
            for machine_id in FACTORY_MACHINES:
                self._machines[(clean_run, machine_id)] = MachineTwinState(device_id=machine_id)
            self._seen_events.pop(clean_run, None)

    def observe_telemetry(self, payload: dict) -> bool:
        """Update simulated process readings from telemetry; returns False on duplicate event_id."""
        if not isinstance(payload, dict):
            raise ValueError("Payload must be a JSON object")
        run_id = validate_run_id(payload.get("run_id", "local"))
        device_id = validate_machine_id(payload.get("device_id") or payload.get("machine_id"))
        event_id = payload.get("event_id")
        if not isinstance(event_id, str) or not event_id.strip():
            raise ValueError("event_id is required")

        with self._lock:
            seen = self._seen_events.setdefault(run_id, set())
            if event_id in seen:
                return False
            state = self._get_or_create(run_id, device_id)
            sensor_field = payload.get("sensor_field")
            value = payload.get("value")

            if sensor_field == "machine_temperature":
                if not _is_finite_number(value):
                    raise ValueError("Invalid numeric machine_temperature")
                state.temperature_deg_c = float(value)
            elif sensor_field == "vibration":
                if not _is_finite_number(value):
                    raise ValueError("Invalid numeric vibration")
                state.vibration_mm_s = float(value)
            elif sensor_field == "machine_status":
                if value not in ("normal", "fault"):
                    raise ValueError("Invalid machine_status")
                state.machine_status = value
            elif sensor_field == "production_count":
                if type(value) is not int:
                    raise ValueError("Invalid production_count")
                state.production_count = value
            elif "temperature_deg_c" in payload:
                val = payload["temperature_deg_c"]
                if not _is_finite_number(val):
                    raise ValueError("Invalid temperature_deg_c")
                state.temperature_deg_c = float(val)
                if state.temperature_deg_c > 80:
                    state.cooling_fan = "on"
                    state.temperature_deg_c = 82.0
            elif "vibration_mm_s" in payload:
                val = payload["vibration_mm_s"]
                if not _is_finite_number(val):
                    raise ValueError("Invalid vibration_mm_s")
                state.vibration_mm_s = float(val)
                if state.vibration_mm_s > 10:
                    state.machine_control = "slow"
                    state.speed_rpm = 60
            elif "machine_status" in payload:
                val = payload["machine_status"]
                if val not in ("normal", "fault"):
                    raise ValueError("Invalid machine_status")
                state.machine_status = val
                if val == "fault":
                    state.warning_alarm = "on"
                    state.fault_warning_visible = True
            elif "production_count" in payload:
                val = payload["production_count"]
                target = payload.get("target_count", 100)
                if type(val) is not int or type(target) is not int:
                    raise ValueError("Invalid production_count")
                state.production_count = val
                state.target_count = target
                if val >= target:
                    state.conveyor_control = "stopped"
                    state.throughput_items_min = 0
            elif "link_state" in payload or "maintenance_id" in payload:
                link_val = payload.get("link_state", state.link_state)
                if link_val not in ("online", "stale"):
                    raise ValueError("Invalid link_state")
                state.link_state = link_val
                maint = payload.get("maintenance_id")
                if isinstance(maint, str) and maint.strip() and maint not in state.maintenance_ids:
                    state.maintenance_ids.append(maint)
            else:
                raise ValueError("Missing typed sensor field")

            seen.add(event_id)
            state.last_event_id = event_id
            return True

    def apply_command(self, payload: dict) -> dict:
        """Apply an authorised command and return the correlated state report payload."""
        if not isinstance(payload, dict):
            raise ValueError("Command payload must be a JSON object")
        run_id = validate_run_id(payload.get("run_id", "local"))
        device_id = validate_machine_id(payload.get("device_id"))
        command_name = payload.get("command")
        if not isinstance(command_name, str) or command_name not in COMMAND_SPECS:
            raise ValueError(f"Unsupported command: {command_name!r}")

        role = payload.get("role", "viewer")
        if role not in AUTHORISED_CONTROL_ROLES:
            raise PermissionError(f"Role {role!r} is not permitted to issue remote commands")

        command_event_id = payload.get("command_id") or payload.get("event_id")
        if not isinstance(command_event_id, str) or not command_event_id.strip():
            command_event_id = str(uuid4())

        spec = COMMAND_SPECS[command_name]
        with self._lock:
            state = self._get_or_create(run_id, device_id)
            if state.link_state == "stale":
                raise RuntimeError(f"Remote control denied: {device_id} link is stale")

            setattr(state, spec["field"], spec["reported_state"])
            if command_name == "start fan":
                state.temperature_deg_c = 82.0
            elif command_name == "slow machine":
                state.speed_rpm = 60
            elif command_name == "activate alarm":
                state.fault_warning_visible = True
            elif command_name == "stop conveyor":
                state.throughput_items_min = 0
            state.last_command_id = command_event_id

            timestamp = self._utcnow().isoformat().replace("+00:00", "Z")
            return {
                "event_id": f"state-{uuid4().hex[:12]}",
                "command_event_id": command_event_id,
                "run_id": run_id,
                "device_id": device_id,
                "command": command_name,
                "actuator_type": spec["actuator_type"],
                "reported_state": spec["reported_state"],
                "simulated_effect": spec["simulated_effect"],
                "effect_value": spec["effect_value"],
                "effect_unit": spec["effect_unit"],
                "timestamp": timestamp,
            }
