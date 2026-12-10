"""MQTT command publisher for Scenario S02 Factory Management."""

from __future__ import annotations

import json
import os

import paho.mqtt.client as mqtt

from configurations.factory_registry import s02_client_id, s02_command_topic
from mqtt_connection import MqttConnection


class FactoryMqtt:
    def __init__(self, connection_factory=MqttConnection) -> None:
        run_id = os.getenv("S02_RUN_ID") or os.getenv("PUBLIC_MQTT_RUN_ID") or "local"
        host = os.getenv("S02_MQTT_HOST") or os.getenv("PUBLIC_MQTT_HOST", "public-broker")
        port = int(os.getenv("S02_MQTT_PORT") or os.getenv("PUBLIC_MQTT_PORT", "1883"))
        self.connection = connection_factory(
            s02_client_id(run_id, "backend"),
            host=host,
            port=port,
        )

    @property
    def connected(self) -> bool:
        return self.connection.connected.is_set()

    def start(self) -> None:
        self.connection.start()

    def stop(self) -> None:
        self.connection.stop()

    def publish_command(self, run_id: str, device_id: str, payload: dict, timeout: float = 2.0) -> bool:
        if not self.connected:
            return False
        topic = s02_command_topic(run_id, device_id)
        try:
            result = self.connection.client.publish(topic, json.dumps(payload), qos=1, retain=False)
            if result.rc != mqtt.MQTT_ERR_SUCCESS:
                return False
            result.wait_for_publish(timeout=timeout)
            return result.is_published()
        except (RuntimeError, ValueError, OSError):
            return False
