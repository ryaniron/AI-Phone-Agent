import os
import json
import asyncio
import logging
from livekit import api
from livekit.agents import AgentSession, RoomInputOptions

from src.utils.logging import get_logger
from src.agents.outbound_agents.dispatch_call_agent.session import build_session, room_input_options
from src.agents.outbound_agents.dispatch_call_agent.outbound_tools import dispatch_details
from src.agents.outbound_agents.dispatch_call_agent.assistant import OutboundCaller  # your existing agent
from config.settings import get_env_variable

logger = get_logger()

async def run_outbound_flow(ctx, metadata: str):
    """
    Orchestrates the call:
    1) Parse dispatch metadata
    2) (Optional) Build load context (you already have this, call here)
    3) Start AgentSession
    4) SIP dial; wait for answer
    5) Hand participant to agent
    """

    # 1) Parse dispatch metadata
    data = json.loads(metadata or "{}")
    try:
        phone = data["phone_number"]
        load_id = data["load_id"]
    except KeyError:
        raise ValueError(f"Invalid job metadata: {metadata}")

    # 2) Build context (you already have logic; call it here if needed)
    # context = await build_context(load_id)

    # Your agent instance
    agent = OutboundCaller(
        name="Jayden",
        appointment_time="next Tuesday at 3pm",  # placeholder; replace if your script sets this
        dial_info={"phone_number": phone, "load_id": load_id},
    )
    await agent.prepare_dispatch()
    await agent.update_tools(agent.tools + [dispatch_details])

    # 3) Start session BEFORE dialing
    session: AgentSession = build_session()
    session_started = asyncio.create_task(
        session.start(agent=agent, room=ctx.room, room_input_options=room_input_options())
    )

    # 4) Dial via SIP trunk
    try:
        await ctx.api.sip.create_sip_participant(
            api.CreateSIPParticipantRequest(
                room_name=ctx.room.name,
                sip_trunk_id=get_env_variable("SIP_TRUNK_ID", section="livekit"),
                sip_call_to=phone,
                participant_identity=phone,
                wait_until_answered=True,
            )
        )

        # Wait for session ready and callee join
        await session_started
        participant = await ctx.wait_for_participant(identity=phone)
        logger.info(f"Participant joined: {participant.identity}")
        agent.set_participant(participant)

        # Wait for participant to say hello/hi before starting
        while True:
            user_input = await session.listen(
                stop_phrases=["hello", "hi"],  # optional shortcut
                timeout=10  # seconds
            )

            if not user_input:
                # user didn’t say anything, you decide: retry, or break/end
                await session.say("Can you hear me?", allow_interruptions=True)
                continue

            text = user_input.text.strip().lower()
            if "hello" in text or "hi" in text:
                # proceed with your prompt/questions
                await session.say("Great, let's get started.", allow_interruptions=True)
                break

    except api.TwirpError as e:
        logger.error(
            f"Error creating SIP participant: {e.message}, "
            f"SIP status: {e.metadata.get('sip_status_code')} {e.metadata.get('sip_status')}"
        )
        ctx.shutdown()
