import requests
import time
from apscheduler.schedulers.background import BackgroundScheduler
import threading
import json
from config.settings import get_env_variable

# --- Config ---
API_KEY = "5aef7e8a-3868-43dc-b4f9-2ae24c1c8f1d"
USERNAME = "superadmin.user1@hwyhaul.com"
PASSWORD = "password"
# AUTH_URL = "https://qa.sentinel.hwyhaul.com/core/hwyhaul/services/auth/login"
# LOADS_SEARCH_URL = "https://qa.sentinel.hwyhaul.com/core/hwyhaul/services/loads/search?size=10"
# GET_LOAD_BY_ID_URL= "https://qa.sentinel.hwyhaul.com/core/hwyhaul/services/loads"
hwyhaul_backend_endpoint = get_env_variable("HWYHAUL_BACKEND_ENDPOINT", section="app")

AUTH_URL = hwyhaul_backend_endpoint + "/hwyhaul/services/auth/login"
LOADS_SEARCH_URL = hwyhaul_backend_endpoint + "/hwyhaul/services/loads/search?size=10"
GET_LOAD_BY_ID_URL= hwyhaul_backend_endpoint + "/hwyhaul/services/loads"

# --- Global Cache ---
auth_token = None
load_cache = {}

def login_and_get_token():
    global auth_token
    print("Logging in to get new token...")
    try:
        response = requests.post(
            AUTH_URL,
            headers={
                "x-api-key": API_KEY,
                "Content-Type": "application/json"
            },
            json={
                "username": USERNAME,
                "password": PASSWORD
            }
        )

        print("Status Code (Login):", response.status_code)

        if response.status_code == 200:
            data = response.json()
            #print("Full login response:", data)

            token = data.get("data", {}).get("authToken")  # Might need to change this depending on structure
            if token:
                auth_token = token
                print("Got and stored auth token.")
            else:
                print("Login successful but no token in response.")
        else:
            print(f"Login failed: {response.status_code} - {response.text}")
    except Exception as e:
        print("Error during login:", str(e))

def fetch_load_by_id(load_id: str) -> str:
    global auth_token
    url = f"{GET_LOAD_BY_ID_URL}/{load_id}"

    if not auth_token:
        print("No auth token, attempting login...")
        login_and_get_token()
        if not auth_token:
            print("Skipping load fetch due to missing auth token.")
            return
    headers = {
        "x-api-key": API_KEY,
        "x-hh-token": auth_token,
        "Content-Type": "application/json"
    }

    try:
        response = requests.get(url, headers=headers)
        response.raise_for_status()  # Raises an HTTPError for bad responses (4xx, 5xx)
        return response.text  # Return JSON as string
    except requests.RequestException as e:
        print(f"API request failed: {e}")
        raise

def fetch_ai_agent_loads():
    global auth_token
    print("Fetching pre-warm load data...")

    if not auth_token:
        print("No auth token, attempting login...")
        login_and_get_token()
        if not auth_token:
            print("Skipping load fetch due to missing auth token.")
            return

    headers = {
        "x-api-key": API_KEY,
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
    host = "https://qa.sentinel.hwyhaul.com"
    try:
        response = requests.post(
            LOADS_SEARCH_URL,
            headers=headers,
            json=load_search_payload
        )

        #print("Status Code (Load Fetch):", response.status_code)
        #print("Response Headers:", response.headers)

        if response.status_code == 200:
            data = response.json()
            load_cache['timestamp'] = time.time()
            loads = data.get("content", [])
            for load in loads:
                load_id = load["id"]
                offer_url = f"{host}/core/hwyhaul/services/loads/{load_id}/offer"
                offer_response = requests.get(url=offer_url, headers=headers)
                if offer_response.status_code == 200:
                    load['offer'] = offer_response.json()
                else:
                    print(f"[Err] offer details not found for load {load_id}")
            load_cache['data'] = loads
            #print(f"Load_cache {loads}")
            output_file = "loads_offer.json"
            with open(output_file, "w") as f:
                json.dump(load_cache, f, indent=2)
            return #{"loads": loads}
    except Exception as e:
        print("Error fetching loads:", str(e))
    
# --- Startup Tasks ---
login_and_get_token()
fetch_ai_agent_loads()

# --- Scheduled Jobs ---
scheduler = BackgroundScheduler()
scheduler.add_job(fetch_ai_agent_loads, 'interval', minutes=10)
scheduler.add_job(login_and_get_token, 'interval', minutes=45)  # refresh token proactively
scheduler.start()

# --- Keep script alive ---
def run_forever():
    while True:
        time.sleep(60)

#threading.Thread(target=run_forever).start()