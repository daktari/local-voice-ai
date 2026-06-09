import logging
import os
from typing import Any

from dotenv import load_dotenv
import httpx
from livekit.agents import (
    Agent,
    AgentServer,
    AgentSession,
    APIConnectOptions,
    JobContext,
    JobProcess,
    cli,
    function_tool,
    RunContext,
)
from livekit.agents.voice.agent_session import SessionConnectOptions
from livekit.agents.voice import room_io
from livekit.plugins import silero, openai
# from livekit.plugins.turn_detector.multilingual import MultilingualModel

logger = logging.getLogger("agent")

load_dotenv(".env.local")

class Assistant(Agent):
    def __init__(self) -> None:
        super().__init__(
            instructions="""You are a helpful voice assistant. Give very short answers in 1-2 sentences. Be friendly and direct.""",
        )

    @function_tool()
    async def multiply_numbers(
        self,
        context: RunContext,
        number1: int,
        number2: int,
    ) -> dict[str, Any]:
        """Multiply two numbers.
        
        Args:
            number1: The first number to multiply.
            number2: The second number to multiply.
        """

        return f"The product of {number1} and {number2} is {number1 * number2}."

server = AgentServer()

def prewarm(proc: JobProcess):
    proc.userdata["vad"] = silero.VAD.load()

server.setup_fnc = prewarm

@server.rtc_session()
async def my_agent(ctx: JobContext):
    ctx.log_context_fields = {
        "room": ctx.room.name,
    }

    llama_model = os.getenv("LLAMA_MODEL", "qwen3-4b")
    llama_base_url = os.getenv("LLAMA_BASE_URL", "http://llama_cpp:11434/v1")
    llama_timeout = float(os.getenv("LLAMA_TIMEOUT_SECONDS", "240"))
    llama_max_completion_tokens = int(os.getenv("LLAMA_MAX_COMPLETION_TOKENS", "48"))
    stt_timeout = float(os.getenv("STT_TIMEOUT_SECONDS", "60"))
    tts_timeout = float(os.getenv("TTS_TIMEOUT_SECONDS", "90"))

    stt_provider = os.getenv("STT_PROVIDER", "nemotron").lower()
    if stt_provider == "whisper":
        default_stt_base_url = "http://whisper:80/v1"
        default_stt_model = "Systran/faster-whisper-small"
    else:
        default_stt_base_url = "http://nemotron:8000/v1"
        default_stt_model = "nemotron-speech-streaming"

    stt_base_url = os.getenv("STT_BASE_URL", default_stt_base_url)
    stt_model = os.getenv("STT_MODEL", default_stt_model)
    stt_api_key = os.getenv("STT_API_KEY", "no-key-needed")

    logger.info(
        "Starting agent with STT provider=%s model=%s base_url=%s",
        stt_provider,
        stt_model,
        stt_base_url,
    )

    session = AgentSession(
        stt=openai.STT(
            base_url=stt_base_url,
            # base_url="http://localhost:11435/v1", # uncomment for local testing
            model=stt_model,
            api_key=stt_api_key
        ),
        llm=openai.LLM(
            base_url=llama_base_url,
            # base_url="http://localhost:11436/v1", # uncomment for local testing
            model=llama_model,
            api_key="no-key-needed",
            max_completion_tokens=llama_max_completion_tokens,
            timeout=httpx.Timeout(
                connect=10.0,
                read=llama_timeout,
                write=30.0,
                pool=10.0,
            ),
        ),
        tts=openai.TTS(
            base_url="http://kokoro:8880/v1",
            # base_url="http://localhost:8880/v1", # uncomment for local testing
            model="kokoro",
            voice="af_nova",
            api_key="no-key-needed"
        ),
        # turn_detection=MultilingualModel(),  # Disabled due to SSL download issues
        vad=ctx.proc.userdata["vad"],
        preemptive_generation=True,
        conn_options=SessionConnectOptions(
            stt_conn_options=APIConnectOptions(
                max_retry=1,
                retry_interval=1.0,
                timeout=stt_timeout,
            ),
            llm_conn_options=APIConnectOptions(
                max_retry=0,
                retry_interval=1.0,
                timeout=llama_timeout,
            ),
            tts_conn_options=APIConnectOptions(
                max_retry=1,
                retry_interval=1.0,
                timeout=tts_timeout,
            ),
        ),
    )

    await session.start(
        agent=Assistant(),
        room=ctx.room,
        room_input_options=room_io.RoomInputOptions(
            close_on_disconnect=False,
            pre_connect_audio=False,  # Don't wait for audio before connecting
        ),
    )

    await ctx.connect()

if __name__ == "__main__":
    cli.run_app(server)
