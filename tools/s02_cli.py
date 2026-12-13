"""Scenario S02 CLI for fixture injection, independent MQTT observation, inspection, faults, and scoped reset."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen
from uuid import uuid4

import paho.mqtt.client as mqtt
import yaml

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from configurations.factory_registry import s02_client_id, s02_telemetry_topic

CASES_PATH = ROOT / "fixtures/scenario-cases.yml"


def load_cases() -> dict:
    return yaml.safe_load(CASES_PATH.read_text(encoding="utf-8"))


def resolve_fixture(case_or_fixture_id: str) -> dict:
    matrix = load_cases()
    by_fixture = {item["id"]: item for item in matrix["fixtures"]}
    if case_or_fixture_id in by_fixture:
        return dict(by_fixture[case_or_fixture_id])
    for case in matrix["public_cases"]:
        if case["id"] == case_or_fixture_id:
            fid = case["fixture_ids"][0]
            return dict(by_fixture[fid])
    raise ValueError(f"Unknown case or fixture ID: {case_or_fixture_id!r}")


def build_injection_payload(
    case_id: str | None = None,
    fixture_file: Path | None = None,
    run_id: str = "synthetic-run-01",
    event_id: str | None = None,
    fresh_id: bool = False,
    fresh_payload: bool = False,
) -> tuple[str, dict]:
    if fixture_file is not None:
        payload = json.loads(fixture_file.read_text(encoding="utf-8"))
        fid = payload.get("event_id", "custom")
    else:
        if not case_id:
            raise ValueError("Provide --case or --file")
        fixture = resolve_fixture(case_id)
        fid = fixture["id"]
        payload = dict(fixture["payload"])

    if fresh_payload:
        if isinstance(payload.get("fresh_payload"), dict):
            payload = dict(payload["fresh_payload"])
        payload.pop("write_fault", None)

    payload["run_id"] = run_id
    if event_id:
        payload["event_id"] = event_id
    elif fresh_id:
        payload["event_id"] = f"{payload.get('event_id', 's02')}-{uuid4().hex[:8]}"
    payload.setdefault("device_id", payload.get("machine_id", "MACHINE-01"))
    return fid, payload


def http_json(method: str, url: str, body: dict | None = None, role: str = "operator") -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode("utf-8")
    req = Request(
        url,
        data=data,
        method=method,
        headers={"Content-Type": "application/json", "X-S02-Role": role},
    )
    try:
        with urlopen(req, timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as exc:
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(raw)
        except json.JSONDecodeError:
            parsed = {"raw": raw}
        return exc.code, parsed


def cmd_inject(args) -> None:
    fid, payload = build_injection_payload(
        case_id=args.case,
        fixture_file=args.file,
        run_id=args.run_id,
        event_id=args.event_id,
        fresh_id=args.fresh_id,
        fresh_payload=args.fresh_payload,
    )
    host = "test.mosquitto.org" if args.external else args.mqtt_host
    port = 1883 if args.external else args.mqtt_port
    topic = s02_telemetry_topic(payload["run_id"], payload["device_id"])
    client_id = f"{s02_client_id(payload['run_id'], 'injector')}-{uuid4().hex[:4]}"

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    client.connect(host, port, keepalive=30)
    client.loop_start()
    try:
        info = client.publish(topic, json.dumps(payload), qos=1, retain=False)
        info.wait_for_publish(timeout=5)
        if not info.is_published():
            raise RuntimeError("MQTT QoS 1 publish was not acknowledged")
    finally:
        client.disconnect()
        client.loop_stop()

    print(json.dumps({
        "published": True,
        "fixture_id": fid,
        "broker": f"{host}:{port}",
        "client_id": client_id,
        "topic": topic,
        "event_id": payload["event_id"],
        "device_id": payload["device_id"],
        "payload": payload,
    }, indent=2))


def cmd_observe(args) -> None:
    host = "test.mosquitto.org" if args.external else args.mqtt_host
    port = 1883 if args.external else args.mqtt_port
    client_id = f"{s02_client_id(args.run_id, 'observer')}-{uuid4().hex[:4]}"
    topic_filter = f"128-354/s02/{args.run_id}/#"

    def on_connect(client, userdata, flags, reason_code, properties):
        if reason_code.is_failure:
            raise RuntimeError(f"Observer connect failed: {reason_code}")
        client.subscribe(topic_filter, qos=1)
        print(f"[observer] client_id={client_id} broker={host}:{port} subscribed={topic_filter}", flush=True)

    def on_message(client, userdata, msg):
        now = datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        text = msg.payload.decode("utf-8", errors="replace")
        try:
            parsed = json.loads(text)
            ev_id = parsed.get("event_id")
            cmd_id = parsed.get("command_event_id")
        except json.JSONDecodeError:
            parsed, ev_id, cmd_id = text, None, None
        print(json.dumps({
            "observed_at_utc": now,
            "topic": msg.topic,
            "event_id": ev_id,
            "command_event_id": cmd_id,
            "payload": parsed,
        }), flush=True)

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=client_id)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(host, port, keepalive=60)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        client.disconnect()


def cmd_command(args) -> None:
    body = {
        "run_id": args.run_id,
        "device_id": args.device,
        "command": args.command,
        "role": args.role,
    }
    if args.event_id:
        body["event_id"] = args.event_id
    status, data = http_json("POST", f"{args.api_url.rstrip('/')}/api/v1/s02/commands", body, role=args.role)
    print(json.dumps({"http_status": status, "response": data}, indent=2))


def cmd_inspect(args) -> None:
    status, data = http_json("GET", f"{args.api_url.rstrip('/')}/api/v1/s02/events/{args.event_id}")
    print(json.dumps({"http_status": status, "api_result": data}, indent=2))


def cmd_reset(args) -> None:
    status, data = http_json(
        "POST",
        f"{args.api_url.rstrip('/')}/api/v1/s02/reset",
        {"run_id": args.run_id, "seed": not args.no_seed},
        role="operator",
    )
    print(json.dumps({"http_status": status, "response": data}, indent=2))


def cmd_fault(args) -> None:
    status, data = http_json(
        "POST",
        f"{args.api_url.rstrip('/')}/api/v1/s02/faults",
        {"fault": args.fault, "enabled": args.enable, "run_id": args.run_id},
        role="operator",
    )
    print(json.dumps({"http_status": status, "response": data}, indent=2))


def cmd_replay(args) -> None:
    compose_cmd = ["docker", "compose"]
    if args.project:
        compose_cmd.extend(["-p", args.project])
    py_code = (
        "import os, json; from psycopg_pool import ConnectionPool; from factory_store import FactoryStore; "
        "pool = ConnectionPool(os.environ['DATABASE_URL'], min_size=1, max_size=2, timeout=5); "
        f"print(json.dumps(FactoryStore(pool).replay_raw_event({args.event_id!r}))); pool.close()"
    )
    res = subprocess.run(compose_cmd + ["exec", "-T", "ingestion", "python", "-c", py_code], cwd=ROOT, text=True, capture_output=True)
    if res.returncode != 0:
        sys.exit(res.stderr or res.stdout)
    print(res.stdout.strip())


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default="http://127.0.0.1:18000")
    parser.add_argument("--mqtt-host", default="127.0.0.1")
    parser.add_argument("--mqtt-port", type=int, default=11883)
    parser.add_argument("--external", action="store_true", help="Use test.mosquitto.org:1883")

    sub = parser.add_subparsers(dest="action", required=True)

    p_inj = sub.add_parser("inject", help="Publish a synthetic case or JSON fixture preserving event_id and device_id")
    p_inj.add_argument("--case", help="Case ID (e.g. S02-C20) or Fixture ID (e.g. S02-X20)")
    p_inj.add_argument("--file", type=Path, help="Custom JSON fixture file")
    p_inj.add_argument("--run-id", default="synthetic-run-01")
    p_inj.add_argument("--event-id", help="Override event_id (e.g. fresh UUID)")
    p_inj.add_argument("--fresh-id", action="store_true", help="Append fresh random suffix to fixture event_id")
    p_inj.add_argument("--fresh-payload", action="store_true", help="Use nested fresh_payload (e.g. S02-C24 post-restore event) without write_fault")
    p_inj.set_defaults(func=cmd_inject)

    p_obs = sub.add_parser("observe", help="Run independent MQTT observer for 128-354/s02/{run_id}/#")
    p_obs.add_argument("--run-id", required=True)
    p_obs.set_defaults(func=cmd_observe)

    p_cmd = sub.add_parser("command", help="Send role-checked actuator command via API")
    p_cmd.add_argument("--run-id", default="synthetic-run-01")
    p_cmd.add_argument("--device", default="MACHINE-01")
    p_cmd.add_argument("--command", required=True)
    p_cmd.add_argument("--role", default="operator", choices=["operator", "supervisor", "viewer"])
    p_cmd.add_argument("--event-id")
    p_cmd.set_defaults(func=cmd_command)

    p_ins = sub.add_parser("inspect", help="Inspect raw, processed, and audit records by event_id")
    p_ins.add_argument("--event-id", required=True)
    p_ins.set_defaults(func=cmd_inspect)

    p_rst = sub.add_parser("reset", help="Reset only the scoped synthetic run_id and restore clean seed")
    p_rst.add_argument("--run-id", required=True)
    p_rst.add_argument("--no-seed", action="store_true")
    p_rst.set_defaults(func=cmd_reset)

    p_flt = sub.add_parser("fault", help="Arm or disarm F-02 write fault or F-04 SQL read outage")
    p_flt.add_argument("--fault", required=True, choices=["sql_read_outage", "single_sql_write_fault"])
    group = p_flt.add_mutually_exclusive_group(required=True)
    group.add_argument("--enable", action="store_true")
    group.add_argument("--disable", action="store_false", dest="enable")
    p_flt.add_argument("--run-id")
    p_flt.set_defaults(func=cmd_fault)

    p_rep = sub.add_parser("replay", help="Explicitly replay a raw-only event from F-02 into processed SQL")
    p_rep.add_argument("--event-id", required=True)
    p_rep.add_argument("--project", help="Optional docker compose project name")
    p_rep.set_defaults(func=cmd_replay)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
