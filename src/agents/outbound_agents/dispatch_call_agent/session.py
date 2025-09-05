from livekit.agents import AgentSession, RoomInputOptions
from livekit.plugins import deepgram, openai, cartesia, silero, noise_cancellation
from livekit.plugins.turn_detector.english import EnglishModel


def build_session() -> AgentSession:
    # Mirrors your previous stack
    return AgentSession(
        turn_detection=EnglishModel(),
        stt=deepgram.STT(model="nova-3", language="en-US"),
        llm=openai.LLM(model="gpt-4o"),
        tts=cartesia.TTS(model="sonic-2", voice="f786b574-daa5-4673-aa0c-cbe3e8534c02"),
        vad=silero.VAD.load(),
        # To switch to Realtime LLM:
        # llm=openai.realtime.RealtimeModel()
    )


def room_input_options() -> RoomInputOptions:
    return RoomInputOptions(
        noise_cancellation=noise_cancellation.BVCTelephony(),
    )
