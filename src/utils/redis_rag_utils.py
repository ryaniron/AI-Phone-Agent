import redis
import json
from typing import Dict, Optional, List, Union
from src.clients.redis_client import get_redis_client
from src.utils.load_summary_utils import generate_load_summary, extract_origin_destination_from_waypoints

def store_load_offer(load_dto: Union[str, Dict], offer_data: Union[str, Dict]) -> None:
    """
        Store or update a load in Redis under its unique load ID.
        Accepts a dict or JSON string as input.
        """
    if isinstance(offer_data, str):
        try:
            offer_data = json.loads(offer_data)
        except json.JSONDecodeError:
            raise ValueError("Invalid JSON string passed to store_load_offer")

    offer_dto = offer_data.get("offerDto")
    load_id = offer_dto.get("loadId")

    if not load_id:
        raise ValueError("offer_data must contain 'loadId' field")

    summary = generate_load_summary(load_dto, offer_dto)
    origin_and_destination = extract_origin_destination_from_waypoints(load_dto)

    redis_key = f"offer:load_id:{load_id}"

    r = get_redis_client()
    r.hset(redis_key, mapping={
        "summary": summary,
        "load_json": json.dumps(load_dto),
        "offer_json": json.dumps(offer_dto),
        "origin_city": origin_and_destination.get("origin_city"),
        "origin_state": origin_and_destination.get("origin_state"),
        "destination_city": origin_and_destination.get("destination_city"),
        "destination_state": origin_and_destination.get("destination_state"),
    })

def evict_load_offer(load_id: Union[str, Dict]) -> None:
    """
        Remove offer against a load in Redis under its unique load ID.
        """
    redis_key = f"offer:load_id:{load_id}"
    r = get_redis_client()
    r.delete(redis_key)

def delete_load_offer(load_id: str) -> None:
    """
    Remove a load from Redis.
    """
    redis_key = f"offer:load_id:{load_id}"
    r = get_redis_client()
    r.delete(redis_key)

def delete_load(load_id: str) -> None:
    """
    Remove a load from Redis.
    """
    redis_key = f"load:{load_id}"
    r = get_redis_client()
    r.delete(redis_key)

def get_all_published_loads() -> List[Dict]:
    """
    Retrieve all PUBLISHED loads from Redis.
    """
    results = []
    r = get_redis_client()
    for key in r.scan_iter("offer:load_id:*"):
        raw = r.get(key)
        try:
            results.append(json.loads(raw))
        except Exception:
            continue
    return results

def search_loads_in_redis(origin: str, destination: Optional[str] = None) -> List[Dict]:
    r = get_redis_client()
    matching_results = []

    origin = origin.lower()
    destination = destination.lower() if destination else None

    for key in r.scan_iter("offer:load_id:*"):
        if not r.exists(key):
            continue

        origin_city = r.hget(key, "origin_city")
        origin_state = r.hget(key, "origin_state")
        destination_city = r.hget(key, "destination_city")
        destination_state = r.hget(key, "destination_state")

        origin_match = (
            origin.lower() in (origin_city or "").lower()
            or origin.lower() in (origin_state or "").lower()
        )

        if not origin_match:
            continue

        if destination:
            destination_match = (
                destination.lower() in (destination_city or "").lower()
                or destination.lower() in (destination_state or "").lower()
            )
            if not destination_match:
                continue

        summary = r.hget(key, "summary")
        load_json = r.hget(key, "load_json")
        offer_json = r.hget(key, "offer_json")

        load_id = key.split(":")[-1]
        matching_results.append({
            # "load_id": load_id,
            "summary": summary if summary else "",
            # "load_json": json.loads(load_json),
            # "offer_json": json.loads(offer_json)
        })

    return matching_results

def get_load_by_id(load_id: str) -> Dict:
    """
    Retrieve a specific load by its ID from Redis.
    """
    redis_key = f"load:{load_id}"
    r = get_redis_client()
    raw = r.get(redis_key)
    return json.loads(raw) if raw else None