import logging
from livekit.agents import JobContext
from src.utils.logging import get_logger
from src.agents.outbound_agents.dispatch_call_agent.outbound_flow import run_outbound_flow

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def entrypoint(ctx: JobContext):
    logger.info(f"Connecting to room {ctx.room.name}")
    await ctx.connect()

    # Each dispatch carries metadata (phone_number, load_id) from the consumer
    await run_outbound_flow(ctx, ctx.job.metadata)
