"""Scenario S02 Factory Management registry, MQTT topics, and command specs."""

from __future__ import annotations

from types import MappingProxyType

SCENARIO_ID = "S02"
FACTORY_MACHINES = ("MACHINE-01", "MACHINE-02")

SENSOR_SPECS = MappingProxyType({
    "machine_temperature": {"unit": "deg C", "kind": "numeric", "threshold": 80.0},
    "vibration": {"unit": "mm/s", "kind": "numeric", "threshold": 10.0},
    "machine_status": {"unit": "enum", "kind": "enum", "allowed": ("normal", "fault")},
    "production_count": {"unit": "items", "kind": "int", "target": 100},
})

COMMAND_SPECS = MappingProxyType({
    "start fan": {
        "behaviour_id": "S02-B01",
        "actuator_type": "cooling fan",
        "field": "cooling_fan",
        "reported_state": "on",
        "simulated_effect": "machine temperature falls to 82 deg C",
        "effect_field": "temperature_deg_c",
        "effect_value": 82,
        "effect_unit": "deg C",
    },
    "slow machine": {
        "behaviour_id": "S02-B02",
        "actuator_type": "machine control",
        "field": "machine_control",
        "reported_state": "slow",
        "simulated_effect": "machine speed falls from 100 to 60 rpm",
        "effect_field": "speed_rpm",
        "effect_value": 60,
        "effect_unit": "rpm",
    },
    "activate alarm": {
        "behaviour_id": "S02-B03",
        "actuator_type": "warning alarm",
        "field": "warning_alarm",
        "reported_state": "on",
        "simulated_effect": "fault warning visible",
        "effect_field": "fault_warning_visible",
        "effect_value": "on",
        "effect_unit": "enum",
    },
    "stop conveyor": {
        "behaviour_id": "S02-B04",
        "actuator_type": "conveyor control",
        "field": "conveyor_control",
        "reported_state": "stopped",
        "simulated_effect": "conveyor throughput becomes 0 items/min",
        "effect_field": "throughput_items_min",
        "effect_value": 0,
        "effect_unit": "items/min",
    },
})

AUTHORISED_CONTROL_ROLES = frozenset(("operator", "supervisor"))


def validate_run_id(run_id: object) -> str:
    if not isinstance(run_id, str) or not run_id.strip() or "/" in run_id or "+" in run_id or "#" in run_id:
        raise ValueError("run_id must be a non-empty single-level string")
    return run_id.strip()


def validate_machine_id(device_id: object) -> str:
    if not isinstance(device_id, str) or device_id not in FACTORY_MACHINES:
        raise ValueError(f"Unsupported factory machine: {device_id!r}")
    return device_id


def s02_telemetry_topic(run_id: str, device_id: str) -> str:
    return f"128-354/s02/{validate_run_id(run_id)}/telemetry/{validate_machine_id(device_id)}"


def s02_command_topic(run_id: str, device_id: str) -> str:
    return f"128-354/s02/{validate_run_id(run_id)}/command/{validate_machine_id(device_id)}"


def s02_state_topic(run_id: str, device_id: str) -> str:
    return f"128-354/s02/{validate_run_id(run_id)}/state/{validate_machine_id(device_id)}"


def s02_client_id(run_id: str, role: str) -> str:
    clean_run = validate_run_id(run_id)
    if not isinstance(role, str) or not role.strip():
        raise ValueError("role must be a non-empty string")
    return f"s02-{clean_run}-{role.strip()}"
