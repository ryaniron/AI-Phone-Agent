from livekit.agents import (
    AgentSession,
    RoomInputOptions,
    AudioConfig,
    BackgroundAudioPlayer,
    BuiltinAudioClip,
    llm)
from livekit.plugins import (
    openai,
    cartesia,
    deepgram,
    noise_cancellation,
    silero,
)
from livekit.plugins.turn_detector.multilingual import MultilingualModel

from openai import OpenAI
from src.utils.logging import get_logger

async def on_text_query(input_text: str, agent, session, client):
        logger = get_logger()
        logger.info(f"Text query handler invoked with input: '{input_text}'")
        try:
            response = await agent.handle_text_query(input_text, client=client)
            logger.info(f"Text query response: {response}")
            return response
        except Exception as e:
            logger.error(f"Error handling text query: {str(e)}")
            return {"error": f"Error processing query: {str(e)}"}

async def setup_session(ctx, agent):
    logger = get_logger()
    agent_llm = openai.LLM(
        model="gpt-4o-mini",
        temperature=0.5,
    )
    client = OpenAI()
    async def preprocess_text_to_intent(assistant: AgentSession, chat_ctx: llm.ChatContext):
        response = on_text_query(assistant.history[-1], agent, assistant, client)
        chat_ctx.messages.append(response)

    session = AgentSession(
        stt=deepgram.STT(model="nova-3", language="en-US"),
        #before_llm_cb=preprocess_text_to_intent,
        llm=agent_llm,
        tts=cartesia.TTS(model="sonic-2", voice="f786b574-daa5-4673-aa0c-cbe3e8534c02"),
        vad=silero.VAD.load(),
        turn_detection=MultilingualModel(),
    )

    background_audio = BackgroundAudioPlayer(
        # play office ambience sound looping in the background
        ambient_sound=AudioConfig(BuiltinAudioClip.OFFICE_AMBIENCE, volume=0.6),
        # play keyboard typing sound when the agent is thinking
        thinking_sound=[
            AudioConfig(BuiltinAudioClip.KEYBOARD_TYPING, volume=0.6),
            AudioConfig(BuiltinAudioClip.KEYBOARD_TYPING2, volume=0.5),
        ],
    )

    await background_audio.start(room=ctx.room, agent_session=session)
    await session.start(
        room=ctx.room,
        agent=agent,
        room_input_options=RoomInputOptions(
            noise_cancellation=noise_cancellation.BVCTelephony(),
        ),
    )

    logger.info("Agent session started.")
    return session
