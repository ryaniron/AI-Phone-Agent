import json
import random
import sys
import uuid
import asyncio
import aiohttp
import threading
from livekit import agents
from livekit.agents import JobProcess
from src.consumers.pubsub_runner import launch_all_listeners

import src.services.load_logic as load_logic
from src.agents.tools import postman_login_async
from src.agents.inbound_agent.assistant import Assistant
from config.settings import load_config, get_env_variable, export_section_to_env, log_env_snapshot
from src.services.livekit_service import start_room_egress, initiate_sip_call
from src.services.session import setup_session
from src.utils.logging import get_logger
from urllib.parse import urljoin

# Define your greeting templates
hwyhaul_api_key = get_env_variable("HWYHAUL_API_KEY", section="app")
hwyhaul_backend_endpoint = get_env_variable("HWYHAUL_BACKEND_ENDPOINT", section="app")
search_loads_api = urljoin(hwyhaul_backend_endpoint,
                           "/core/hwyhaul/services/loads/search?size=10")

GREETINGS = [
    "Highway Haul. How can I help you",
    "This is Highway Haul! How can I help you",
    "Hi there! How can I assist you today?"
]
async def generate_transaction_id():
    tx_id = str(uuid.uuid4())
    print(f"transaction_id {tx_id}")
    return {"transaction_id": tx_id}

async def fetch_loads_and_offers():
    async with aiohttp.ClientSession() as client:
        auth_token = await postman_login_async(client)
        if not auth_token:
            error_msg = "[DEBUG] Failed to authenticate for fetching loads."
            print(error_msg)
            return {"error": error_msg}
        print("Fetching pre-warm load data...")

        headers = {
            "x-api-key": hwyhaul_api_key,
            "x-hh-token": auth_token,
            "Content-Type": "application/json"
        }

        load_search_payload = {
            
            "createdAtDaysLimit": 90,
            "excludeTestLoads": True,
            "status": ["PUBLISHED"],
            # "includeAIAgentLoadBoardActivePostings": "true"
            "page": 0,
            "size": 10
        }
        try:
            response = requests.post(
                search_loads_api,
                headers=headers,
                json=load_search_payload
            )

            print("Status Code (Load Fetch): ", response.status_code)
            print("Response Headers:", response.headers)

            if response.status_code == 200:
                data = response.json()
                #load_cache['timestamp'] = time.time()
                load_offer = {}
                loads = data.get("content", [])
                for load in loads:
                    load_id = load["id"]
                    offer_url = f"{hwyhaul_backend_endpoint}/core/hwyhaul/services/loads/{load_id}/offer"
                    offer_response = requests.get(url=offer_url, headers=headers)
                    if offer_response.status_code == 200:
                        load['offer'] = offer_response.json()
                    else:
                        print(f"[Err] offer details not found for load {load_id}")
                load_offer['data'] = loads
                print(f"Load_cache {loads}")
                output_file = "loads_offer.json"
                with open(output_file, "w") as f:
                    json.dump(load_cache, f, indent=2)
                return {"load_offer": load_offer}
        except Exception as e:
            print("Error fetching loads:", str(e))

def prewarm_fnc(proc: JobProcess):
    print("Prewarming... fetching API data.")
    if load_logic.load_cache:
        load_data = load_logic.load_cache.get("data",{})
    else:
        load_data = fetch_loads_and_offers()
    loads = load_data
    print(f"Loads {loads}")
    proc.userdata["loads"] = loads
    print(f"Stored API data in proc.userdata['loads'].")

async def entrypoint(ctx: agents.JobContext):
    logger = get_logger()
    logger.info("Starting voice agent entry ...")

    # Generate a UUID for this call/session
    session_id = str(uuid.uuid4())
    logger.info(f"Generated session ID: {session_id}")

    await ctx.connect()
    #await start_room_egress(ctx, session_id=session_id)  # Pass UUID

    phone_number = None
    if ctx.job.metadata:
        try:
            metadata = json.loads(ctx.job.metadata)
            phone_number = metadata.get("phone_number")
        except json.JSONDecodeError:
            logger.error("Invalid JSON in job metadata")

    if phone_number:
        success = await initiate_sip_call(ctx, phone_number)
        if not success:
            return

    agent = Assistant()
    agent.context_data["transaction_id"] = session_id
    try:
        session = await setup_session(ctx, agent)
        logger.info("Agent session setup completed")
    except Exception as e:
        logger.error(f"Session setup failed: {str(e)}")
        return

    # Pass the LLM instance from the session to handle_text_query
    async def on_text_query(input_text: str):
        logger = get_logger()
        logger.info(f"Text query handler invoked with input: '{input_text}'")
        try:
            response = await agent.handle_text_query(input_text, client=session.llm)
            logger.info(f"Text query response: {response}")
            return response
        except Exception as e:
            logger.error(f"Error handling text query: {str(e)}")
            return {"error": f"Error processing query: {str(e)}"}

    # Register the text query handler
    try:
        
        def on_transcript(transcript):
            try:
                if not transcript.is_final:
                    return
                transcript_text = transcript.transcript.lower()
                async def handle_and_log():
                    #response = await on_text_query(transcript_text)
                    with open("user_speech_log.txt", "a") as f:
                        f.write(f"User: {transcript_text}\n")
                        #f.write(f"Agent: {response}\n")
                    print(f"[DEBUG] Logged transcript: '{transcript_text}' ")#response: {response}")

                asyncio.create_task(handle_and_log())
            except Exception as e:
                print(f"[DEBUG] Error in transcript callback: {e}")
        #session.on("user_input_transcribed", on_transcript)
        logger.info("Text query handler registered successfully")
    except Exception as e:
        logger.error(f"Failed to register text query handler: {str(e)}")
        return

    # Test direct handle_text_query call
    if not phone_number:
        logger.info("Running test text query: 'loads from Chicago'")
        try:
            response = await agent.handle_text_query("loads from Chicago", client=session.llm)
            logger.info(f"Direct test query response: {response}")
        except Exception as e:
            logger.error(f"Direct test query failed: {str(e)}")

    if not phone_number:
        # Select a random greeting from the list
        greeting = random.choice(GREETINGS)
        print(f"Greeting caller with the greeting: {greeting}")

        # Choice 1: Use LLM to reply, LLM might tweak your response
        # await session.generate_reply(instructions=greeting, allow_interruptions=True)

        # Choice 2: Greet as-is
        await session.say(greeting, allow_interruptions=True)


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

    # 🔥 Launch all background pubsub listeners
    launch_all_listeners()

    # Read agent name from configuration
    agent_name = get_env_variable("AGENT_NAME", section="livekit")

    agents.cli.run_app(agents.WorkerOptions(
        entrypoint_fnc=entrypoint,
        agent_name=agent_name,
        prewarm_fnc=prewarm_fnc
    ))
