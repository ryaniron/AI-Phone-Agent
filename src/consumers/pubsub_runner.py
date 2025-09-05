# src/consumers/pubsub_runner.py
import threading
import logging
import sys
import signal

from src.consumers.pubsub_listener import GCPPubSubListener
from src.consumers.pubsub_callbacks import (
    handle_pubsub_load_events,
    handle_pubsub_offer_events,
    handle_pubsub_outbound_events,
)
from config.settings import get_env_variable, load_config, export_section_to_env, log_env_snapshot
from src.utils.logging import get_logger

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

STOP_EVENT = threading.Event()

def start_pubsub_listener(project_id, subscription_id, callback):
    logger.info(f"Starting Pub/Sub listener for subscription: {subscription_id}")
    listener = GCPPubSubListener(
        project_id=project_id,
        subscription_id=subscription_id,
        callback=callback,
    )
    # pass the shared stop event so the listener can shut down when we signal
    listener.listen(stop_event=STOP_EVENT)

def launch_all_listeners():
    project_id = get_env_variable("GCP_PROJECT_ID", section="gcp")

    subscriptions = [
        {
            "name": "load-events",
            "subscription_id": get_env_variable("GCP_SUBSCRIPTION_ID_LOAD_EVENTS", section="gcp"),
            "callback": handle_pubsub_load_events,
        },
        {
            "name": "offer-events",
            "subscription_id": get_env_variable("GCP_SUBSCRIPTION_ID_OFFER_EVENTS", section="gcp"),
            "callback": handle_pubsub_offer_events,
        },
        {
            "name": "outbound-call-events",
            "subscription_id": get_env_variable("GCP_SUBSCRIPTION_ID_TASK_EVENTS", section="gcp"),
            "callback": handle_pubsub_outbound_events,
        },
    ]

    # install signal handlers in the MAIN thread only
    def _handle_signal(signum, frame):
        logger.info(f"Received signal {signum}; stopping all listeners…")
        STOP_EVENT.set()

    signal.signal(signal.SIGINT, _handle_signal)
    signal.signal(signal.SIGTERM, _handle_signal)

    threads = []
    for sub in subscriptions:
        t = threading.Thread(
            target=start_pubsub_listener,
            args=(project_id, sub["subscription_id"], sub["callback"]),
            name=f"listener-{sub['name']}",
            daemon=True,
        )
        t.start()
        threads.append(t)


    # keep the main thread alive & join so signals are processed
    try:
        for t in threads:
            t.join()
    finally:
        STOP_EVENT.set()
        logger.info("Shutdown requested; all listener threads signaled to stop.")

if __name__ == "__main__":
    logger = get_logger()
    env = sys.argv[1] if len(sys.argv) > 1 else "dev"
    config = load_config(env)

    exported = {}
    # make LIVEKIT_URL / LIVEKIT_API_KEY / LIVEKIT_API_SECRET visible to the SDK
    exported.update(export_section_to_env("livekit", cfg=config, overwrite=False) or {})
    # make all GCP visible visible to the SDK
    exported.update(export_section_to_env("gcp", cfg=config, overwrite=False) or {})
    exported.update(export_section_to_env("ai", cfg=config, overwrite=False) or {})

    # Log EVERYTHING in the environment (one-line JSON; secrets redacted)
    # log_env_snapshot(exported, only_keys=exported.keys(), include_all=False, redact=True, logger=logger,
    # json_format=True, prefix="Environment Configuration of this node: ")

    launch_all_listeners()