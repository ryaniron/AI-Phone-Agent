import json
from livekit.agents import function_tool

from config.settings import get_env_variable, load_config
from src.utils.logging import get_logger

hwyhaul_api_key = get_env_variable("HWYHAUL_API_KEY", section="app")
hwyhaul_backend_endpoint = get_env_variable("HWYHAUL_BACKEND_ENDPOINT", section="app")
TOKEN_REFRESH_LEEWAY_SECONDS = 30
logger = get_logger()

@function_tool
async def dispatch_details(details: str):
    """
    Receives the final combined JSON and sends to backend.
    """
    payload = json.loads(details)
    logger.info(f"Dispatch details: {payload}")
    # TODO: POST to your backend (requests/async client)