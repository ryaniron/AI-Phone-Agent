from contextlib import nullcontext
import logging
import redis
import json
import asyncio
from src.utils.redis_rag_utils import store_load_offer, evict_load_offer
from src.services.load_logic import fetch_load_by_id
from config.settings import get_env_variable
from src.dispatch.livekit_dispatcher import create_dispatch_async

# If you store constants centrally, import LIVEKIT_AGENT_NAME, DEFAULT_ROOM_PREFIX
LIVEKIT_AGENT_NAME = get_env_variable("AGENT_NAME", section="livekit")
DEFAULT_ROOM_PREFIX = get_env_variable("DEFAULT_ROOM_PREFIX", section="livekit")

# Optional: configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

def handle_pubsub_load_events(message):
    print(f"Received Pub/Sub 'load' event: {message.data.decode('utf-8')}")

    data = json.loads(message.data.decode("utf-8"))

    # Process load events: "PUBLISHED", "CANCELLED", "BOOKED"
    event_publisher = data.get("application")
    event_resource = data.get("resource")
    event_type = data.get("action")

    load_data = None

    # Add to Redis
    if (event_publisher == "core" and
        event_resource == "load" and
        event_type == "created"):
        load_data = data.get("payload")
        #store_load(load_data)

    # Evict from Redis if
    # 1. Load status changes from 'Published' to 'On Hold'
    if (event_publisher == "core" and
        event_resource == "load" and
        event_type == "modified"):
        load_data = data.get("payload")

        if isinstance(load_data, str):
            try:
                load_data = json.loads(load_data)
            except json.JSONDecodeError:
                raise ValueError("Invalid JSON string passed to store_load_offer")

        load_id = load_data.get("load").get("id")
        load_changes = load_data.get("loadChanges", [])

        if not load_id:
            raise ValueError("load_data must contain 'loadId' field")

        for change in load_changes:
            load_previous_state = change.get("oldValue")
            load_new_state = change.get("newValue")

            if load_previous_state == "PUBLISHED" and load_new_state == "ON_HOLD":
                evict_load_offer(load_id)

    message.ack()

def handle_pubsub_offer_events(message):
    print(f"Received Pub/Sub 'offer' event: {message.data.decode('utf-8')}")

    data = json.loads(message.data.decode("utf-8"))

    # Process load events: "PUBLISHED", "CANCELLED", "BOOKED"
    event_publisher = data.get("application")
    event_resource = data.get("resource")
    event_type = data.get("action")

    offer_data = None

    # Add to Redis
    if (event_publisher == "core" and
        event_resource == "offer" and
        event_type == "CREATED"):

        offer_data = data.get("payload")

        if offer_data:
            # Fetch load metadata via API
            load_id = json.loads(offer_data).get("offerDto").get("loadId")

            load_data = json.loads(fetch_load_by_id(load_id)).get("data")
            store_load_offer(load_data, offer_data)
        else:
            print("No payload in event, skipping Redis storage.")

    # Evict from Redis
    if (event_publisher == "core" and
        event_resource == "offer" and
        event_type == "cancelled"):

        offer_data = data.get("payload")

        if offer_data:
            store_load_offer(offer_data)
        else:
            print("No payload in event, skipping Redis storage.")

    message.ack()

def handle_pubsub_outbound_events(message):
    room_name_prefix = "outbound-uc:dispatch-call"
    """
    Expected event shapes:
      1) {"loadId":"...", "phone":"+1..."}   # direct payload
      2) {"application":"...", "resource":"...", "action":"...", "payload": {"loadId":"...","phone":"+1..."}}
    """
    try:
        raw = message.data.decode("utf-8")
        print(f"Received Pub/Sub 'outbound' event: {message.data.decode('utf-8')}")

        data = json.loads(raw)
        payload = data.get("payload") if isinstance(data, dict) else None
        if payload is None:
            payload = data  # direct shape

        if isinstance(payload, str):
            payload = json.loads(payload)

        load_id = payload.get("loadId")
        phone = payload.get("phone")

        if not load_id or not phone:
            logger.warning("Missing loadId or phone in outbound event; acking and skipping.")
            message.ack()
            return

        room_name = f"{room_name_prefix}-phone:{phone}-load:{load_id}"
        metadata = json.dumps({"use_case":"check-call", "phone_number": phone, "load_id": load_id})
        agent_name = get_env_variable("AGENT_NAME")

        # Option A: async in sync callback
        asyncio.run(create_dispatch_async(
            agent_name=agent_name,
            room_name=room_name,
            metadata=metadata,
        ))

        # Option B: if you created create_dispatch_sync(), call that instead
        # create_dispatch_sync(agent_name=LIVEKIT_AGENT_NAME, room_name=room_name, metadata=metadata)

        message.ack()
        logger.info(f"Dispatch created for agent:{agent_name} outbound loadId={load_id} phone={phone}")

    except Exception as e:
        logger.exception(f"Outbound event handling failed: {e}")
        # For transient errors, you can nack to retry; for permanent ones, ack and log to DLQ.
        message.nack()