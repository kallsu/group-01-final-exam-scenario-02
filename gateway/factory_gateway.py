"""Scenario S02 MQTT bridge hosting simulated MACHINE-01 and MACHINE-02 command/state loop."""

from __future__ import annotations

import json
import logging
import os

import paho.mqtt.client as mqtt

from configurations.factory_registry import s02_client_id, s02_state_topic
from devices.factory_machine import FactoryMachineSimulator
from mqtt_connection import MqttConnection

logger = logging.getLogger(__name__)


class FactoryGateway:
    """Subscribe to S02 telemetry and command topics and publish correlated state reports."""

    def __init__(self, simulator: FactoryMachineSimulator | None = None, connection_factory=MqttConnection) -> None:
        self.simulator = simulator if simulator is not None else FactoryMachineSimulator()
        self.pinned_run_id = os.getenv("S02_RUN_ID") or os.getenv("PUBLIC_MQTT_RUN_ID")
        client_run = self.pinned_run_id or "local"
        host = os.getenv("S02_MQTT_HOST") or os.getenv("PUBLIC_MQTT_HOST", "public-broker")
        port = int(os.getenv("S02_MQTT_PORT") or os.getenv("PUBLIC_MQTT_PORT", "1883"))
        self.mqtt = connection_factory(
            s02_client_id(client_run, "gateway"),
            self._on_connect,
            self._on_message,
            host=host,
            port=port,
        )

    def start(self) -> None:
        self.mqtt.start()

    def stop(self) -> None:
        self.mqtt.stop()

    def _on_connect(self, client: mqtt.Client) -> None:
        scope = self.pinned_run_id if self.pinned_run_id else "+"
        client.subscribe(f"128-354/s02/{scope}/telemetry/+", qos=1)
        client.subscribe(f"128-354/s02/{scope}/command/+", qos=1)
        logger.info("FactoryGateway subscribed to 128-354/s02/%s/{telemetry,command}/+", scope)

    def _on_message(self, client: mqtt.Client, message: mqtt.MQTTMessage) -> None:
        if getattr(message, "retain", False):
            return
        parts = message.topic.split("/")
        if len(parts) != 5 or parts[:2] != ["128-354", "s02"]:
            return
        _, _, topic_run_id, channel, topic_device_id = parts
        try:
            payload = json.loads(message.payload)
            if not isinstance(payload, dict):
                return
        except (UnicodeDecodeError, json.JSONDecodeError):
            logger.warning("Invalid UTF-8 JSON on S02 topic %s", message.topic)
            return

        payload = dict(payload)
        payload.setdefault("run_id", topic_run_id)
        payload.setdefault("device_id", topic_device_id)

        if channel == "telemetry":
            try:
                self.simulator.observe_telemetry(payload)
            except ValueError as exc:
                logger.warning("FactoryGateway ignored invalid telemetry: %s", exc)
        elif channel == "command":
            if payload.get("command") == "__reset__":
                self.simulator.reset_run(topic_run_id)
                return
            try:
                report = self.simulator.apply_command(payload)
            except (ValueError, PermissionError, RuntimeError) as exc:
                logger.warning("FactoryGateway rejected command on %s: %s", message.topic, exc)
                return
            state_topic = s02_state_topic(report["run_id"], report["device_id"])
            self.mqtt.client.publish(state_topic, json.dumps(report), qos=1, retain=False)
            logger.info(
                "Published S02 state report device_id=%s command_event_id=%s state=%s",
                report["device_id"],
                report["command_event_id"],
                report["reported_state"],
            )
