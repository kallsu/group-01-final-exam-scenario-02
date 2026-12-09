"""MQTT subscriber for Scenario S02 telemetry and reported state topics."""

from __future__ import annotations

import json
import logging
import os

import paho.mqtt.client as mqtt


class FactorySubscriber:
    """Subscribe to 128-354/s02/{run_id}/{telemetry,state}/+ with QoS 1."""

    def __init__(self, host: str, port: int, factory_store) -> None:
        self.host = os.getenv("S02_MQTT_HOST") or host
        self.port = int(os.getenv("S02_MQTT_PORT") or port)
        self.store = factory_store
        self.pinned_run_id = os.getenv("S02_RUN_ID") or os.getenv("PUBLIC_MQTT_RUN_ID")
        client_run = self.pinned_run_id or "local"
        self.client_id = f"s02-{client_run}-ingestion"
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id=self.client_id)
        self.client.on_connect = self.on_connect
        self.client.on_message = self.on_message

    def on_connect(self, client, userdata, flags, reason_code, properties) -> None:
        if reason_code.is_failure:
            logging.error("S02 ingestion MQTT connection failed: %s", reason_code)
            return
        scope = self.pinned_run_id if self.pinned_run_id else "+"
        client.subscribe(f"128-354/s02/{scope}/telemetry/+", qos=1)
        client.subscribe(f"128-354/s02/{scope}/state/+", qos=1)
        logging.info("S02 FactorySubscriber (%s) subscribed to 128-354/s02/%s/{telemetry,state}/+", self.client_id, scope)

    def on_message(self, client, userdata, message) -> None:
        if getattr(message, "retain", False):
            return
        parts = message.topic.split("/")
        if len(parts) != 5 or parts[:2] != ["128-354", "s02"]:
            return
        _, _, topic_run_id, channel, topic_device_id = parts
        try:
            payload = json.loads(message.payload)
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.store.record_audit(topic_run_id, None, topic_device_id, "rejected", "Malformed JSON syntax")
            return

        if channel == "telemetry":
            self.store.ingest_telemetry(
                message.topic,
                payload,
                default_run_id=topic_run_id,
                default_device_id=topic_device_id,
            )
        elif channel == "state" and isinstance(payload, dict):
            self.store.record_state_report(payload)

    def run(self) -> None:
        if hasattr(self.store, "ensure_schema"):
            self.store.ensure_schema()
        self.client.connect_async(self.host, self.port, keepalive=60)
        self.client.loop_forever(retry_first_connection=True)
