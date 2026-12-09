"""Run one Lesson 11 gateway instance and the S02 FactoryGateway beside Mosquitto."""

import logging
import signal
from threading import Event

from configurations import logging_configuration  # noqa: F401
from gateway.factory_gateway import FactoryGateway
from gateway.gateway import Gateway

logger = logging.getLogger(__name__)


def main() -> None:
    """Start the Gateway MQTT bridges and keep them running."""

    signal.signal(signal.SIGTERM, signal.default_int_handler)

    gw = Gateway("gw")
    factory_gw = FactoryGateway()
    gw.start()
    factory_gw.start()
    logger.info("Gateway gw and S02 FactoryGateway started")
    try:
        Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        factory_gw.stop()
        gw.stop()


if __name__ == "__main__":
    main()
