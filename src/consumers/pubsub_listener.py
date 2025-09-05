import logging
import threading
import time
from typing import Optional
from typing import Callable
from google.cloud import pubsub_v1

logger = logging.getLogger(__name__)
logging.basicConfig(level=logging.INFO)

class GCPPubSubListener:
    def __init__(self, project_id: str, subscription_id: str, callback: Callable):
        self.project_id = project_id
        self.subscription_id = subscription_id
        self.callback = callback
        self.subscriber = pubsub_v1.SubscriberClient()
        self.subscription_path = self.subscriber.subscription_path(project_id, subscription_id)
        self._stream_future = None

    def _wrapped_callback(self, message: pubsub_v1.subscriber.message.Message):
        try:
            # IMPORTANT: your callback must ack() or nack() on all code paths
            self.callback(message)
        except Exception:
            logger.exception("Error in callback; nacking")
            try:
                message.nack()
            except Exception:
                logger.exception("Failed to nack message")

    def listen(self, stop_event: Optional[threading.Event] = None):
        logger.info(f"Listening to subscription: {self.subscription_path}")

        flow = pubsub_v1.types.FlowControl(max_messages=50, max_bytes=10_000_000)
        self._stream_future = self.subscriber.subscribe(
            self.subscription_path,
            callback=self._wrapped_callback,
            flow_control=flow,
        )
        logger.info(f"Pub/Sub listener started for {self.subscription_path}")

        try:
            if stop_event is None:
                # Block until cancelled or error
                self._stream_future.result()
            else:
                # Poll for stop request from runner
                while not stop_event.is_set():
                    time.sleep(0.5)
                self.stop()
        except Exception as e:
            logger.error(f"Listener error: {e}")
            self.stop()

    def stop(self):
        if self._stream_future and not self._stream_future.cancelled():
            self._stream_future.cancel()
            try:
                self._stream_future.result(timeout=5)
            except Exception:
                pass
        try:
            self.subscriber.close()
        except Exception:
            logger.exception("Error closing subscriber client")
        logger.info("Subscriber shut down cleanly.")