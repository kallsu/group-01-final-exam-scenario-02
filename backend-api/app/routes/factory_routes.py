"""HTTP routes for Scenario S02 Factory Management."""

from __future__ import annotations

from fastapi import APIRouter, Body, Header, Query


class FactoryRoutes:
    def __init__(self, service) -> None:
        self.service = service
        self.router = APIRouter(prefix="/api/v1/s02")
        self.router.add_api_route("/machines", self.machines, methods=["GET"])
        self.router.add_api_route("/events", self.events, methods=["GET"])
        self.router.add_api_route("/events/{event_id}", self.event_by_id, methods=["GET"])
        self.router.add_api_route("/commands", self.command, methods=["POST"], status_code=202)
        self.router.add_api_route("/reset", self.reset, methods=["POST"])
        self.router.add_api_route("/faults", self.faults, methods=["POST"])

    def machines(self, run_id: str | None = None):
        return self.service.machines(run_id=run_id)

    def events(self, run_id: str | None = None, device_id: str | None = None, limit: int = Query(50, ge=1, le=200)):
        return self.service.events(run_id=run_id, device_id=device_id, limit=limit)

    def event_by_id(self, event_id: str):
        return self.service.event_by_id(event_id)

    def command(self, payload: object = Body(...), x_s02_role: str | None = Header(default=None)):
        return self.service.issue_command(payload, header_role=x_s02_role)

    def reset(self, payload: object = Body(...), x_s02_role: str | None = Header(default=None)):
        return self.service.reset_run(payload, header_role=x_s02_role)

    def faults(self, payload: object = Body(...), x_s02_role: str | None = Header(default=None)):
        return self.service.set_fault(payload, header_role=x_s02_role)
