import os

from livekit import api

from config.settings import get_env_variable
from src.utils.logging import get_logger


# async def start_room_egress(ctx):
#     logger = get_logger()
#     try:
#         lkapi = api.LiveKitAPI()
#         req = api.RoomCompositeEgressRequest(
#             room_name=ctx.room.name,
#             audio_only=True,
#             file_outputs=[
#                 api.EncodedFileOutput(
#                     file_type=api.EncodedFileType.OGG,
#                     filepath=f"{ctx.room.name}.ogg",
#                     gcs=api.GCSUpload(
#                         credentials=get_env_variable("GCP_CREDENTIALS_ACCESS_CLOUD_STORAGE"),
#                         bucket=get_env_variable("GCS_BUCKET")
#                     )
#                 )
#             ],
#         )
#         logger.info("Starting room egress to Amazon S3...")
#         egress_info = await lkapi.egress.start_room_composite_egress(req)
#         await lkapi.aclose()
#         egress_id = getattr(egress_info, "egress_id", None) or getattr(egress_info, "egressId", None)
#         logger.info(f"Egress started successfully. Egress ID: {egress_id}")
#     except Exception as e:
#         logger.error(f"Error starting egress: {e}")

async def start_room_egress(ctx, session_id: str):
    env = os.getenv("ENV", "dev")
    logger = get_logger()
    try:
        lkapi = api.LiveKitAPI()

        gcp_cloud_storage_bucket = get_env_variable("GCP_CLOUD_STORAGE_BUCKET", section="gcp")
        gcp_credentials_access_cloud_storage = get_env_variable("GOOGLE_APPLICATION_CREDENTIALS", section="gcp")

        # Read the service account key as string
        with open(gcp_credentials_access_cloud_storage, "r") as f:
            gcs_credentials = f.read()

        object_name = f"recordings/{env}/{session_id}/{ctx.room.name}.ogg"

        gcp_output = api.GCPUpload(
            bucket=gcp_cloud_storage_bucket,
            credentials=gcs_credentials
        )

        req = api.RoomCompositeEgressRequest(
            room_name=ctx.room.name,
            audio_only=True,
            file=api.EncodedFileOutput(
                file_type=api.EncodedFileType.OGG,
                filepath=f"recordings/{env}/{session_id}/{ctx.room.name}",  # <-- Set file path here
                gcp=gcp_output,
            ),
            # preset=api.EncodingOptionsPreset.H264_720P_30,
        )

        logger.info(f"Starting room egress to GCS: gs://{gcp_cloud_storage_bucket}/{object_name}...")
        egress_info = await lkapi.egress.start_room_composite_egress(req)
        await lkapi.aclose()

        egress_id = getattr(egress_info, "egress_id", None) or getattr(egress_info, "egressId", None)
        logger.info(f"Egress started successfully. Egress ID: {egress_id}")

    except Exception as e:
        logger.error(f"Error starting egress: {e}")

async def stop_room_egress(egress_id: str) -> bool:
    """
    Stop a running egress by id.

    Returns True if stopped successfully, False otherwise.
    """
    logger = get_logger()
    try:
        lkapi = api.LiveKitAPI()
        await lkapi.egress.stop_egress(api.StopEgressRequest(egress_id=egress_id))
        await lkapi.aclose()
        logger.info(f"[egress] stopped egress_id={egress_id}")
        return True
    except Exception as e:
        logger.error(f"[egress] failed to stop egress_id={egress_id}: {e}")
        return False

async def initiate_sip_call(ctx, phone_number):
    logger = get_logger()
    logger.info(f"Attempting to place outbound call to: {phone_number}")

    # Read agent name from configuration
    sip_trunk_id = get_env_variable("SIP_TRUNK_ID", section="livekit")

    try:
        await ctx.api.sip.create_sip_participant(api.CreateSIPParticipantRequest(
            room_name=ctx.room.name,
            sip_trunk_id=sip_trunk_id,
            sip_call_to=phone_number,
            participant_identity=phone_number,
            wait_until_answered=True,
        ))
        logger.info(f"Call to {phone_number} was answered.")
    except api.TwirpError as e:
        logger.error(f"Error creating SIP participant: {e.message}")
        await ctx.shutdown()
        return False
    return True
