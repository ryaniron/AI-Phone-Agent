import logging
import sys
from livekit.agents import cli, WorkerOptions
from src.agents.worker import entrypoint
from config.settings import get_env_variable, load_config, export_section_to_env, log_env_snapshot
from src.utils.logging import get_logger

if __name__ == "__main__":
    logger = get_logger()
    # Get environment from command line args; default to 'dev'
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

    # In k8s rely on env vars; for local dev you can dotenv in worker.py if you like
    cli.run_app(
        WorkerOptions(
            entrypoint_fnc=entrypoint,
            agent_name=get_env_variable("AGENT_NAME", section="livekit")  # must match LIVEKIT_AGENT_NAME
        )
    )