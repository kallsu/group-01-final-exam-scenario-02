"""Deterministic Scenario S02 processing rules (S02-G01 to S02-G05) and typed SQL projection."""

from __future__ import annotations

from decimal import Decimal


def _fmt_num(val: float) -> str:
    return str(int(val)) if float(val).is_integer() else str(val)


def evaluate_factory_event(validated: dict) -> dict:
    """Evaluate validated telemetry or rule envelope, keeping typed input separate from effect."""
    mode = validated["mode"]
    field = validated["sensor_field"]
    num = validated["input_numeric"]
    txt = validated["input_text"]
    unit = validated["input_unit"]

    # Mode 1: Telemetry observation (S02-X01..X04, S02-X20, S02-X23..X26)
    # Persists original reading and threshold status without auto-mutating actuators,
    # allowing manual supervisor commands (AC-02, AC-03, AC-06, AC-07) to act on it.
    if mode == "telemetry":
        if field == "machine_temperature":
            status = "high_temperature" if num > 80.0 else "normal"
            return {
                "processed_value": _fmt_num(num),
                "processed_numeric": Decimal(_fmt_num(num)),
                "processed_unit": unit,
                "status": status,
                "rule_id": None,
                "rule_triggered": False,
                "reported_state": None,
                "simulated_effect": None,
                "effect_numeric": None,
                "effect_unit": None,
                "state_updates": {"temperature_deg_c": Decimal(_fmt_num(num))},
                "maintenance_id": None,
            }
        if field == "vibration":
            status = "high_vibration" if num > 10.0 else "normal"
            return {
                "processed_value": _fmt_num(num),
                "processed_numeric": Decimal(_fmt_num(num)),
                "processed_unit": unit,
                "status": status,
                "rule_id": None,
                "rule_triggered": False,
                "reported_state": None,
                "simulated_effect": None,
                "effect_numeric": None,
                "effect_unit": None,
                "state_updates": {"vibration_mm_s": Decimal(_fmt_num(num))},
                "maintenance_id": None,
            }
        if field == "machine_status":
            is_fault = txt == "fault"
            return {
                "processed_value": txt,
                "processed_numeric": None,
                "processed_unit": unit,
                "status": "fault" if is_fault else "normal",
                "rule_id": None,
                "rule_triggered": False,
                "reported_state": None,
                "simulated_effect": None,
                "effect_numeric": None,
                "effect_unit": None,
                "state_updates": {
                    "machine_status": txt,
                    "fault_warning_visible": is_fault,
                },
                "maintenance_id": None,
            }
        if field == "production_count":
            count = int(num)
            target = int(validated.get("target_count", 100))
            return {
                "processed_value": str(count),
                "processed_numeric": Decimal(str(count)),
                "processed_unit": unit,
                "status": "target_reached" if count >= target else "in_progress",
                "rule_id": None,
                "rule_triggered": False,
                "reported_state": None,
                "simulated_effect": None,
                "effect_numeric": None,
                "effect_unit": None,
                "state_updates": {
                    "production_count": count,
                    "target_count": target,
                },
                "maintenance_id": None,
            }

    # Mode 2: Automatic workflow rules (S02-G01..S02-G05, fixtures S02-X05..X09 + boundary cases)
    if field == "machine_temperature":
        if num > 80.0:
            summary = f"fan on; temperature falls {_fmt_num(num)} to 82 deg C"
            return {
                "processed_value": summary,
                "processed_numeric": Decimal("82"),
                "processed_unit": "status",
                "status": "cooling_engaged",
                "rule_id": "S02-G01",
                "rule_triggered": True,
                "reported_state": "on",
                "simulated_effect": summary,
                "effect_numeric": 82,
                "effect_unit": "deg C",
                "state_updates": {
                    "cooling_fan": "on",
                    "temperature_deg_c": Decimal("82"),
                },
                "maintenance_id": None,
            }
        idle_msg = f"heat rule idle at {_fmt_num(num)} deg C"
        return {
            "processed_value": idle_msg,
            "processed_numeric": Decimal(_fmt_num(num)),
            "processed_unit": "status",
            "status": "normal",
            "rule_id": "S02-G01",
            "rule_triggered": False,
            "reported_state": "off",
            "simulated_effect": idle_msg,
            "effect_numeric": num,
            "effect_unit": "deg C",
            "state_updates": {
                "cooling_fan": "off",
                "temperature_deg_c": Decimal(_fmt_num(num)),
            },
            "maintenance_id": None,
        }

    if field == "vibration":
        if num > 10.0:
            summary = "machine reports slow; speed falls 100 to 60 rpm"
            return {
                "processed_value": summary,
                "processed_numeric": Decimal("60"),
                "processed_unit": "status",
                "status": "speed_reduced",
                "rule_id": "S02-G02",
                "rule_triggered": True,
                "reported_state": "slow",
                "simulated_effect": summary,
                "effect_numeric": 60,
                "effect_unit": "rpm",
                "state_updates": {
                    "vibration_mm_s": Decimal(_fmt_num(num)),
                    "machine_control": "slow",
                    "speed_rpm": 60,
                },
                "maintenance_id": None,
            }
        idle_msg = f"vibration rule idle at {_fmt_num(num)} mm/s"
        return {
            "processed_value": idle_msg,
            "processed_numeric": Decimal("100"),
            "processed_unit": "status",
            "status": "normal",
            "rule_id": "S02-G02",
            "rule_triggered": False,
            "reported_state": "normal",
            "simulated_effect": idle_msg,
            "effect_numeric": 100,
            "effect_unit": "rpm",
            "state_updates": {
                "vibration_mm_s": Decimal(_fmt_num(num)),
                "machine_control": "normal",
                "speed_rpm": 100,
            },
            "maintenance_id": None,
        }

    if field == "machine_status":
        if txt == "fault":
            summary = "alarm on and fault warning visible"
            return {
                "processed_value": summary,
                "processed_numeric": None,
                "processed_unit": "status",
                "status": "fault_alarm",
                "rule_id": "S02-G03",
                "rule_triggered": True,
                "reported_state": "on",
                "simulated_effect": summary,
                "effect_numeric": None,
                "effect_unit": "enum",
                "state_updates": {
                    "machine_status": "fault",
                    "warning_alarm": "on",
                    "fault_warning_visible": True,
                },
                "maintenance_id": None,
            }
        idle_msg = "machine normal; alarm idle"
        return {
            "processed_value": idle_msg,
            "processed_numeric": None,
            "processed_unit": "status",
            "status": "normal",
            "rule_id": "S02-G03",
            "rule_triggered": False,
            "reported_state": "off",
            "simulated_effect": idle_msg,
            "effect_numeric": None,
            "effect_unit": "enum",
            "state_updates": {
                "machine_status": "normal",
                "warning_alarm": "off",
                "fault_warning_visible": False,
            },
            "maintenance_id": None,
        }

    if field == "production_count":
        count = int(num)
        target = int(validated.get("target_count", 100))
        if count >= target:
            summary = "conveyor stopped; throughput 0 items/min"
            return {
                "processed_value": summary,
                "processed_numeric": Decimal("0"),
                "processed_unit": "status",
                "status": "batch_completed",
                "rule_id": "S02-G04",
                "rule_triggered": True,
                "reported_state": "stopped",
                "simulated_effect": summary,
                "effect_numeric": 0,
                "effect_unit": "items/min",
                "state_updates": {
                    "production_count": count,
                    "target_count": target,
                    "conveyor_control": "stopped",
                    "throughput_items_min": 0,
                },
                "maintenance_id": None,
            }
        cont_msg = f"batch continues at {count} of {target} items"
        return {
            "processed_value": cont_msg,
            "processed_numeric": Decimal("25"),
            "processed_unit": "status",
            "status": "batch_running",
            "rule_id": "S02-G04",
            "rule_triggered": False,
            "reported_state": "running",
            "simulated_effect": cont_msg,
            "effect_numeric": 25,
            "effect_unit": "items/min",
            "state_updates": {
                "production_count": count,
                "target_count": target,
                "conveyor_control": "running",
                "throughput_items_min": 25,
            },
            "maintenance_id": None,
        }

    if field == "link_maintenance":
        link_state = validated.get("link_state", "stale")
        maint_id = validated.get("maintenance_id")
        if link_state == "stale":
            prefix = f"{maint_id} recorded; " if maint_id else "retained maintenance; "
            summary = f"{prefix}stale alert shown and remote control denied"
            return {
                "processed_value": summary,
                "processed_numeric": None,
                "processed_unit": "status",
                "status": "stale_link",
                "rule_id": "S02-G05",
                "rule_triggered": True,
                "reported_state": "stale",
                "simulated_effect": summary,
                "effect_numeric": None,
                "effect_unit": "status",
                "state_updates": {
                    "link_state": "stale",
                    "stale_alert_visible": True,
                },
                "maintenance_id": maint_id,
            }
        online_msg = f"{maint_id} recorded; link online" if maint_id else "link online"
        return {
            "processed_value": online_msg,
            "processed_numeric": None,
            "processed_unit": "status",
            "status": "online",
            "rule_id": "S02-G05",
            "rule_triggered": False,
            "reported_state": "online",
            "simulated_effect": online_msg,
            "effect_numeric": None,
            "effect_unit": "status",
            "state_updates": {
                "link_state": "online",
                "stale_alert_visible": False,
            },
            "maintenance_id": maint_id,
        }

    raise ValueError(f"Unsupported field for rule evaluation: {field!r}")
