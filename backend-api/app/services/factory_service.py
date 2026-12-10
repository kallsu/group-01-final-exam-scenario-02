"""Domain service enforcing RBAC, stale-link command denial, and S02 queries."""

from __future__ import annotations

from uuid import uuid4

from configurations.factory_registry import (
    AUTHORISED_CONTROL_ROLES,
    COMMAND_SPECS,
    FACTORY_MACHINES,
    validate_run_id,
)


class FactoryDomainError(Exception):
    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


class FactoryService:
    def __init__(self, repository, transport) -> None:
        self.repository = repository
        self.transport = transport

    def start(self) -> None:
        self.transport.start()

    def stop(self) -> None:
        self.transport.stop()

    @staticmethod
    def _require_operator(role: str | None) -> str:
        clean_role = (role or "viewer").strip().lower()
        if clean_role not in AUTHORISED_CONTROL_ROLES:
            raise FactoryDomainError(
                403,
                "forbidden_role",
                f"Role '{clean_role}' is denied remote control; operator role is required.",
            )
        return clean_role

    def machines(self, run_id: str | None = None) -> dict:
        active_run, items = self.repository.machines(run_id)
        return {"run_id": active_run, "machines": items}

    def events(self, run_id: str | None = None, device_id: str | None = None, limit: int = 50) -> dict:
        if device_id is not None and device_id not in FACTORY_MACHINES:
            raise FactoryDomainError(400, "invalid_device", "Unsupported factory machine ID.")
        rows = self.repository.events(run_id=run_id, device_id=device_id, limit=limit)
        return {"items": rows, "total": len(rows)}

    def event_by_id(self, event_id: str) -> dict:
        record = self.repository.event_by_id(event_id)
        if record is None:
            raise FactoryDomainError(404, "not_found", "Event ID not found in raw or processed storage.")
        return record

    def issue_command(self, payload: object, header_role: str | None = None) -> dict:
        if not isinstance(payload, dict):
            raise FactoryDomainError(400, "invalid_request", "Expected a JSON command object.")

        # 1. Server-side RBAC check BEFORE any MQTT publication (AC-11 / S02-C22)
        effective_role = header_role if header_role is not None else payload.get("role")
        role = self._require_operator(effective_role if isinstance(effective_role, str) else "viewer")

        device_id = payload.get("device_id")
        if not isinstance(device_id, str) or device_id not in FACTORY_MACHINES:
            raise FactoryDomainError(404, "unknown_device", "Unknown factory machine ID.")

        command_name = payload.get("command")
        if not isinstance(command_name, str) or command_name not in COMMAND_SPECS:
            raise FactoryDomainError(400, "invalid_command", "Unsupported factory actuator command.")

        try:
            run_id = validate_run_id(payload.get("run_id") or self.repository.latest_run_id())
        except ValueError as exc:
            raise FactoryDomainError(400, "invalid_run_id", str(exc)) from exc

        # 2. Stale-link denial BEFORE any MQTT publication (AC-10 / S02-C09)
        if self.repository.machine_link_state(run_id, device_id) == "stale":
            raise FactoryDomainError(
                409,
                "stale_link_denied",
                f"Remote control denied: {device_id} has a stale link.",
            )

        command_event_id = payload.get("event_id") or payload.get("command_id") or f"cmd-{uuid4().hex[:12]}"
        if not isinstance(command_event_id, str) or not command_event_id.strip():
            raise FactoryDomainError(400, "invalid_event_id", "event_id must be a non-empty string.")

        envelope = {
            "event_id": command_event_id.strip(),
            "command_id": command_event_id.strip(),
            "run_id": run_id,
            "device_id": device_id,
            "command": command_name,
            "role": role,
        }
        if not self.transport.publish_command(run_id, device_id, envelope):
            raise FactoryDomainError(503, "publication_failed", "MQTT command publication was not acknowledged.")

        return {
            "command_event_id": envelope["event_id"],
            "run_id": run_id,
            "device_id": device_id,
            "command": command_name,
            "state": "accepted_pending_report",
        }

    def reset_run(self, payload: object, header_role: str | None = None) -> dict:
        if not isinstance(payload, dict):
            raise FactoryDomainError(400, "invalid_request", "Expected a JSON reset object.")
        effective_role = header_role if header_role is not None else payload.get("role", "operator")
        self._require_operator(effective_role if isinstance(effective_role, str) else "viewer")
        try:
            run_id = validate_run_id(payload.get("run_id", "synthetic-run-01"))
        except ValueError as exc:
            raise FactoryDomainError(400, "invalid_run_id", str(exc)) from exc
        seed = bool(payload.get("seed", True))
        result = self.repository.reset_run(run_id, seed=seed)
        if self.transport.connected:
            self.transport.publish_command(run_id, "MACHINE-01", {"run_id": run_id, "device_id": "MACHINE-01", "command": "__reset__"})
        return result

    def set_fault(self, payload: object, header_role: str | None = None) -> dict:
        if not isinstance(payload, dict):
            raise FactoryDomainError(400, "invalid_request", "Expected a JSON fault object.")
        effective_role = header_role if header_role is not None else payload.get("role", "operator")
        self._require_operator(effective_role if isinstance(effective_role, str) else "viewer")
        fault = payload.get("fault")
        enabled = bool(payload.get("enabled", False))
        run_id = payload.get("run_id")
        if fault == "sql_read_outage":
            return self.repository.set_read_outage(enabled, run_id=run_id)
        if fault == "single_sql_write_fault":
            return self.repository.arm_write_fault(enabled, run_id=run_id)
        raise FactoryDomainError(400, "invalid_fault", "Supported faults: sql_read_outage, single_sql_write_fault.")
