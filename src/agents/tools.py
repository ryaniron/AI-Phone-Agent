from typing import Annotated, Optional

import aiohttp
import json
from datetime import datetime, timedelta, timezone
import os
from livekit.agents import function_tool, RunContext, get_job_context

from config.settings import get_env_variable, load_config
from src.utils.logging import get_logger

hwyhaul_api_key = get_env_variable("HWYHAUL_API_KEY", section="app")
hwyhaul_backend_endpoint = get_env_variable("HWYHAUL_BACKEND_ENDPOINT", section="app")
TOKEN_REFRESH_LEEWAY_SECONDS = 30
#_hwyhaul_auth_token: str | None = None
#_hwyhaul_token_expires_at: datetime | None = None
logger = get_logger()

async def postman_login_async(client_session: aiohttp.ClientSession) -> Optional[str]:
    """
    Performs an asynchronous login to the HwyHaul API using aiohttp.
    
    Args:
        client_session (aiohttp.ClientSession): An aiohttp client session to use for the request.

    Returns:
        str | None: The authentication token if login is successful, otherwise None.
    """
    #global _hwyhaul_auth_token

    # If we already have a token, return it (simple caching)
    #if _hwyhaul_auth_token:
        #print("Using cached HwyHaul auth token.")
        #return _hwyhaul_auth_token

    host = hwyhaul_backend_endpoint
    headers = {
        "Content-Type": "application/json",
        "x-api-key": hwyhaul_api_key # Correctly use the variable
    }
    payload = {
        "username": "superadmin.user1@hwyhaul.com",
        "password": "password"
    }
    url = f"{host}/core/hwyhaul/services/auth/login"

    try:
        timeout = aiohttp.ClientTimeout(total=15)
        async with client_session.post(url, headers=headers, json=payload, timeout=timeout) as response:
            response.raise_for_status()
            data = await response.json()

            if response.status == 200 and data is not None and data.get("code") == "OK":
                auth_token = data.get("data", {}).get("authToken")
                expires_in = data.get("data", {}).get("expiresIn")

                if auth_token:
                    _hwyhaul_auth_token = auth_token
                    if expires_in:
                        _hwyhaul_token_expires_at = (
                            datetime.now(timezone.utc) + timedelta(seconds=expires_in) - timedelta(seconds=TOKEN_REFRESH_LEEWAY_SECONDS)
                        )
                        print(f"[DEBUG] HwyHaul login successful, token expires at {_hwyhaul_token_expires_at}")
                    return auth_token
    except Exception as e:
        print(f"[DEBUG] HwyHaul login error: {e}")
    return None

async def fetch_load_by_id(load_uuid):
    async with aiohttp.ClientSession() as client:
        auth_token = await postman_login_async(client)
        if not auth_token:
            error_msg = "[DEBUG] Failed to authenticate for carrier lookup."
            print(error_msg)
            return {"error": error_msg}
        
        host = hwyhaul_backend_endpoint
        path = "/core/hwyhaul/services/loads/"

        url = f"{host}{path}{load_uuid}"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": hwyhaul_api_key,
            "x-hh-token": auth_token
        }
        try:
            async with client.get(url, headers=headers) as response:
                response.raise_for_status()
                load_result = await response.json()
                if response.status == 200:
                    return load_result.get("data")
                else:
                    error_msg = f"Load lookup failed for {load_uuid}"
                    print(error_msg)
                    return {"error": error_msg}
        except Exception as e:
            print(f"[DEBUG] Load lookup failed: {e}")
            return {"error": str(e)}
    return load_result

async def fetch_offer_by_id(load_uuid):
    async with aiohttp.ClientSession() as client:
        auth_token = await postman_login_async(client)
        if not auth_token:
            error_msg = "[DEBUG] Failed to authenticate for carrier lookup."
            print(error_msg)
            return {"error": error_msg}
        
        host = hwyhaul_backend_endpoint
        path = "/core/hwyhaul/services/loads/"

        url = f"{host}{path}{load_uuid}/offer"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": hwyhaul_api_key,
            "x-hh-token": auth_token
        }
        try:
            async with client.get(url, headers=headers) as response:
                response.raise_for_status()
                offer_result = await response.json()
                if response.status == 200:
                    return offer_result.get("data")
                else:
                    error_msg = f"Offer lookup failed for {load_uuid}"
                    print(error_msg)
                    return {"error": error_msg}
        except Exception as e:
            print(f"[DEBUG] Offer lookup failed: {e}")
            return {"error": str(e)}
    return offer_result

async def get_carrier_details_by_mcnumber(MC_Number: int):
    """
    Performs an asynchronous carrier lookup based on the provided MC_Number by the caller.

    Args:
        context - working run context.
        MC_Number - the number used to lookup the carrier details

    """
    async with aiohttp.ClientSession() as client:
        auth_token = await postman_login_async(client)
        if not auth_token:
            error_msg = "[DEBUG] Failed to authenticate for carrier lookup."
            print(error_msg)
            return {"error": error_msg}
        
        host = hwyhaul_backend_endpoint
        path = "/core/hwyhaul/onboarding/carriers/search-onboarding-data"
        query_params = f"mcNumber={MC_Number}"

        url = f"{host}{path}?{query_params}"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": hwyhaul_api_key,
            "x-hh-token": auth_token
        }
        #payload = {"prefix": MC_Number}
        carrier_test = {
            "carrierId": "a587dcf7-2a0a-4fd5-9952-cacd70fb9de6",
            "companyId": "77888c9d-5681-4ced-9741-9480da995302",
            "carrierName": "AR Logistics LLC",
            "isCarrierAssociated": "true",
            "complianceResults": [
                {
                    "source": "HIGHWAY",
                    "status": "Success",
                    "overallResult": "PASS"
                }
            ]
        }
        print(f"header {headers}")
        try:
            async with client.get(url, headers=headers) as response:
                response.raise_for_status()
                carrier_data = await response.json()
                print(f"carrier lookup response {response}")
                if response.status == 200:
                    carrier_info = carrier_data
                    compliance = carrier_data.get("complianceResults", [])
                    print(f"Carrier lookup successful for MC {MC_Number}: {carrier_data}")
                    return {"mc_number": MC_Number, "carrier_id": carrier_test.get("carrierId"), "carrier_name": carrier_test.get("carrierName"), "compliance": "PASS"}#compliance['overallResult']}
                else:
                    error_msg = f"Carrier lookup failed for MC {MC_Number}. Status: {response.status}, Response: {carrier_info}"
                    print(error_msg)
                    return {"error": error_msg}
        except Exception as e:
            print(f"[DEBUG] Carrier lookup failed: {e}")
            return {"error": str(e)}

async def get_load_by_reference(ref_number: str):
    """
    Performs an asynchronous load fetching and matching with the refNumber.

    Args:
        context - working run context.
        refNumber - the load number caller is interested in

    """
    ctx = get_job_context()
    load_details = ctx.proc.userdata["loads"]
    print(f"load_data {load_details}")
    if not load_details:
        return {"error": "No loads available"}
    for load in load_details:
        print(f"load {load}")
        load_dat_posts = load.get("loadBoardActivePostings",[])
        print(f"load_dat_posts{load_dat_posts}")
        #postId = ""
        if not load_dat_posts:
            return {"error":"DAT post not available"}
        for DAT_post in load_dat_posts:
            postId = DAT_post.get("postId", "")
            print(f"postId is {postId} user queried refNumber {ref_number}")
        if postId == "":
            return {"error": "No loads published"}
        def debug_chars(s):
            return [(c, ord(c)) for c in s]

        load_number = str(postId.strip())
        user_number = str(ref_number).strip()

        print("Load Number Chars:", debug_chars(load_number))
        print("User Input Chars:", debug_chars(user_number))
        if postId == ref_number:
            print(f"loadNumber{load}")
            return {"load": load}
    return {"error": "No available loads"}


async def get_loads_by_city(origin_city: str, destination_city: str = None):
    ctx = get_job_context()
    all_loads = ctx.proc.userdata["loads"]

    def normalize(val):
        return val.strip().lower() if isinstance(val, str) else ""

    def pickup_matches(load):
        if not origin_city:
            return True

        pickup_norm = normalize(origin_city)
        addr = load.get("origAddress", {})
        city = normalize(addr.get("city", ""))
        zip_code = normalize(addr.get("zip", ""))
        single_line = normalize(addr.get("singleLineAddress", ""))
        lat, lon = addr.get("lat"), addr.get("lon")

        if pickup_norm in city or pickup_norm in zip_code or pickup_norm in single_line:
            return True

        return False

    def dropoff_matches(load):
        if not destination_city:
            return True

        drop = normalize(destination_city)
        addr = load.get("destAddress", {})
        city = normalize(addr.get("city", ""))
        zip_code = normalize(addr.get("zip", ""))
        single_line = normalize(addr.get("singleLineAddress", ""))

        if drop in city or drop in zip_code or drop in single_line:
            return True

        return False

    # Try to find a matching load
    for load in all_loads:
        if pickup_matches(load) and dropoff_matches(load):
            return {
                "matched_load": load,
                "match_type": "exact"
            }

    # If no exact match, optionally return first nearby one by zip prefix or lat/lon distance (not implemented here)
    return {
        "matched_load": None,
        "match_type": "none"
    }

async def load_booking_interaction(transaction_id: str, carrier_id:str, carrier_name:str, mc_number: str, load_uuid:str, agreed_rate:int, transaction_status:str, transaction_summary:str, caller_phone:str, agent_phone:str):
    async with aiohttp.ClientSession() as client:
        auth_token = await postman_login_async(client)
        if not auth_token:
            error_msg = "[DEBUG] Failed to authenticate for load booking interactions post."
            print(error_msg)
            return {"error": error_msg}
        timestamp = datetime.now().isoformat() + "Z"
        host = hwyhaul_backend_endpoint
        path = "/core/hwyhaul/services/load-booking-interactions"
        #TODO: Remove hardcoded values from here
        payload = {
            "AI_AGENT_TRANSACTION_ID": transaction_id,
            "CARRIER_NAME": carrier_name,
            "MC_NUMBER":mc_number,
            #"US_DOT_NUMBER":USDOT,
            "CALLER_PHONE_NUMBER": caller_phone,
            "AGENT_PHONE_NUMBER": agent_phone, 
            "AGENT_NAME": "Siri",
            "LOAD_UUID": load_uuid,
            "ENTITY_TYPE": "LOAD",
            "OFFER_LAST_QUOTED": agreed_rate,
            "VIN":"7JKM",
            "TRANSACTION_STATUS": transaction_status,
            "TIMESTAMP_UTC": timestamp,
            "TRANSACTION_SUMMARY":transaction_summary,
            "DRIVERS": [{
                "DRIVER_NAME": "Sam",
                "DRIVER_PHONE": "5103928745"
            }]
        }
        url = f"{host}{path}"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": hwyhaul_api_key,
            "x-hh-token": auth_token
        }
        print(f"payload {payload} \n header {headers}")
        try:
            async with client.post(url, headers=headers, json=payload) as response:
                response.raise_for_status()
                response_data = await response.json()
                print(f"load booking interaction {response.headers}")
                if response.status == 200 and response_data and isinstance(response_data, (dict, list)):
                    print(f"Load booking interaction sent")
                    return response_data
                else:
                    error_msg = f"Error sending booking interaction. Status: {response.status}, Response: {response_data}"
                    print(error_msg)
                    return {"error": error_msg}
        except Exception as e:
            print(f"[DEBUG] booking interaction send failed: {e} \n header {response.headers}")
            return {"error": str(e)}

async def post_load_booking(load_uuid: str, transaction_id: str, carrier_id: str, carrier_name: str, mc_number: str, carrier_status: str, agreed_rate: int):
    async with aiohttp.ClientSession() as client:
        auth_token = await postman_login_async(client)
        if not auth_token:
            error_msg = "[DEBUG] Failed to authenticate for carrier lookup."
            print(error_msg)
            return {"error": error_msg}
        
        host = "https://qa.sentinel.hwyhaul.com"
        path = "/core/hwyhaul/services/load-booking-interactions/load/"
        process = f"/post-process"
        payload = {
            "AI_AGENT_TRANSACTION_ID": transaction_id,
            "CARRIER_ID": carrier_id,
            "CARRIER_NAME": carrier_name,
            "MC_NUMBER":mc_number,
            #"US_DOT_NUMBER":USDOT,
            "CARRIER_STATUS": "REGISTERED",
            "AGREED_RATE": agreed_rate
        }
        url = f"{host}{path}{load_uuid}{process}"
        headers = {
            "Content-Type": "application/json",
            "x-api-key": hwyhaul_api_key,
            "x-hh-token": auth_token
        }
        print(f"payload {payload}")
        try:
            async with client.post(url, headers=headers, json=payload) as response:
                response.raise_for_status()
                #carrier_data = await response.json()
                print(f"post load booking {response}")
                if response.status == 200: # and carrier_data and isinstance(carrier_data, (dict, list)):
                    print(f"Load posting successful")
                    return {"Booking Status": "Successful"}
                else:
                    error_msg = f"Load booking error. Status: {response.status}, Response: {data}"
                    print(error_msg)
                    return {"error": error_msg}
        except Exception as e:
            print(f"[DEBUG] Load booking failed: {e}")
            return {"error": str(e)}