import logging
import os
from queue import Queue
from threading import Thread
from time import monotonic

from psycopg_pool import ConnectionPool

from database import Database
from event_transformer import EventTransformer
from factory_store import FactoryStore
from factory_subscriber import FactorySubscriber
from subscriber import Subscriber
from worker import Worker


class IngestionApplication:
    """Configure one shared queue and connection pool for Lesson 11 and S02 subscriber workers."""

    def positive_int(self, name, default):
        """Read a positive integer setting, warning when a default is used."""
        value = os.getenv(name)
        try:
            result = int(value)
            if result > 0:
                return result
        except (TypeError, ValueError):
            pass
        logging.warning("%s missing or invalid; using %s", name, default)
        return default

    def run(self):
        """Start the configured threads and wait for their network loops."""
        database_url = os.getenv("DATABASE_URL")
        if not database_url:
            raise RuntimeError("DATABASE_URL is required")
        host = os.getenv("MQTT_HOST", "public-broker")
        if not os.getenv("MQTT_HOST"):
            logging.warning("MQTT_HOST missing; using public-broker")
        port = self.positive_int("MQTT_PORT", 1883)
        subscribers = self.positive_int("SUBSCRIBER_THREADS", 1)
        workers = self.positive_int("TRANSFORMER_THREADS", 1)
        queue = Queue()
        # A single pool is shared by all subscriber and transformer threads.
        with ConnectionPool(database_url, min_size=1, max_size=max(6, subscribers + workers + 2), timeout=5) as pool:
            store, transformer = Database(pool), EventTransformer()
            s02_store = FactoryStore(pool)
            for index in range(workers):
                Thread(target=Worker(queue, store, transformer).run, name=f"transformer-{index + 1}", daemon=True).start()
            threads = []
            clients = []
            s02_sub = None
            s02_thread = None
            try:
                for index in range(subscribers):
                    subscriber = Subscriber(host, port, queue, store, transformer, index + 1, subscribers)
                    clients.append(subscriber.client)
                    # Disconnect normally releases loop_forever. Daemon mode is
                    # a fallback if an unavailable broker delays its shutdown.
                    thread = Thread(target=subscriber.run, name=f"subscriber-{index + 1}", daemon=True)
                    thread.start()
                    threads.append(thread)

                s02_sub = FactorySubscriber(host, port, s02_store)
                s02_thread = Thread(target=s02_sub.run, name="s02-subscriber", daemon=True)
                s02_thread.start()

                for thread in threads:
                    thread.join()
                s02_thread.join()
            finally:
                # Stop MQTT callbacks before the shared pool context closes.
                for client in clients:
                    try:
                        client.disconnect()
                    except Exception as exc:
                        logging.warning("Subscriber disconnect failed: %s", type(exc).__name__)
                if s02_sub is not None:
                    try:
                        s02_sub.client.disconnect()
                    except Exception as exc:
                        logging.warning("S02 subscriber disconnect failed: %s", type(exc).__name__)
                deadline = monotonic() + 2
                for thread in threads:
                    thread.join(timeout=max(0, deadline - monotonic()))
                if s02_thread is not None:
                    s02_thread.join(timeout=1)
