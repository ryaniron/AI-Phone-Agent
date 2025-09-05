# src/dispatch/livekit_dispatcher.py
import logging
from livekit import api

logger = logging.getLogger("livekit-dispatcher")

async def create_dispatch_async(*, agent_name: str, room_name: str, metadata: str):
    """
    Async LiveKit Agent Dispatch creator.
    """
    lkapi = api.LiveKitAPI()
    try:
        req = api.CreateAgentDispatchRequest(
            agent_name=agent_name,
            room=room_name,
            metadata=metadata,
        )
        dispatch = await lkapi.agent_dispatch.create_dispatch(req)
        logger.info(f"Created dispatch id={dispatch.id} room={room_name}")
        return dispatch
    finally:
        await lkapi.aclose()
