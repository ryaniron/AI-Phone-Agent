from __future__ import annotations
import asyncio
import logging
from dotenv import load_dotenv
import json
import os
from livekit import api
from livekit.agents import (
    AgentSession,
    JobContext,
    function_tool,
    cli,
    WorkerOptions,
    RoomInputOptions
)
from livekit.plugins import (
    deepgram,
    openai,
    cartesia,
    silero,
    noise_cancellation,  # noqa: F401
)
from livekit.plugins.turn_detector.english import EnglishModel
from src.utils.logging import get_logger
from src.agents.outbound_agents.dispatch_call_agent.assistant import OutboundCaller
from config.settings import get_env_variable

logger = logging.getLogger("outbound-caller")
logger.setLevel(logging.INFO)

@function_tool
async def dispatch_details(details: str):
    """
    This tool should receive the final combined json as an argument and send to backend to post node
    """
    logger.info(f"details str {details}")
    details_json = json.loads(details)
    logger.info(f"Dispatch details{details_json}")

async def create_explicit_dispatch():
    lkapi = api.LiveKitAPI()
    dispatch = await lkapi.agent_dispatch.create_dispatch(
        api.CreateAgentDispatchRequest(
            agent_name=get_env_variable("AGENT_NAME", section="livekit"), room="room-33vovquZuxGi", metadata='{"phone_number": "+16509245622"}'
        )
    )
    print("created dispatch", dispatch)

    dispatches = await lkapi.agent_dispatch.list_dispatch(room_name="room-33vovquZuxGi")
    print(f"there are {len(dispatches)} dispatches in room-33vovquZuxGi")
    await lkapi.aclose()


async def entrypoint(ctx: JobContext):
    logger.info(f"connecting to room {ctx.room.name}")
    await ctx.connect()
    
    outbound_trunk_id = os.getenv("SIP_TRUNK_ID")
    # when dispatching the agent, we'll pass it the approriate info to dial the user
    # dial_info is a dict with the following keys:
    # - phone_number: the phone number to dial
    # - transfer_to: the phone number to transfer the call to when requested
    dial_info = json.loads(ctx.job.metadata)
    participant_identity = phone_number = dial_info["phone_number"]
    # look up the user's phone number and appointment details
    agent = OutboundCaller(
        name="Jayden",
        appointment_time="next Tuesday at 3pm",
        dial_info=dial_info,
    )
    await agent.prepare_dispatch()
    await agent.update_tools(agent.tools + [dispatch_details])
    # the following uses GPT-4o, Deepgram and Cartesia
    session = AgentSession(
        turn_detection=EnglishModel(),
        stt=deepgram.STT(model="nova-3", language="en-US"),
        llm=openai.LLM(model="gpt-4o"),
        tts=cartesia.TTS(model="sonic-2", voice="f786b574-daa5-4673-aa0c-cbe3e8534c02"),
        vad=silero.VAD.load(),
        # you can also use a speech-to-speech model like OpenAI's Realtime API
        # llm=openai.realtime.RealtimeModel()
    )
    # start the session first before dialing, to ensure that when the user picks up
    # the agent does not miss anything the user says
    session_started = asyncio.create_task(
        session.start(
            agent=agent,
            room=ctx.room,
            room_input_options=RoomInputOptions(
                # enable Krisp background voice and noise removal
                noise_cancellation=noise_cancellation.BVCTelephony(),
            ),
        )
    )
    # `create_sip_participant` starts dialing the user
    try:
        await ctx.api.sip.create_sip_participant(
            api.CreateSIPParticipantRequest(
                room_name=ctx.room.name,
                sip_trunk_id=outbound_trunk_id,
                sip_call_to=phone_number,
                participant_identity=participant_identity,
                # function blocks until user answers the call, or if the call fails
                wait_until_answered=True,
            )
        )
        # wait for the agent session start and participant join
        await session_started
        participant = await ctx.wait_for_participant(identity=participant_identity)
        logger.info(f"participant joined: {participant.identity}")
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
            f"error creating SIP participant: {e.message}, "
            f"SIP status: {e.metadata.get('sip_status_code')} "
            f"{e.metadata.get('sip_status')}"
        )
        ctx.shutdown()

if __name__ == "__main__":   
    # load environment variables, this is optional, only used for local development
    # comment this during production
    load_dotenv(dotenv_path=".env.dev")
    # This is to make an outbound call
    # TODO: This needs to be called when OUTBOUND event is triggered
    asyncio.run(create_explicit_dispatch())

    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name=get_env_variable("AGENT_NAME", section="livekit")
        )
    )
