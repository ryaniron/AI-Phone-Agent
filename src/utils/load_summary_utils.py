from datetime import datetime
from typing import Dict, Any

def format_datetime(raw: str) -> str:
    try:
        raw_clean = raw.split("[")[0].strip()
        dt = datetime.fromisoformat(raw_clean)
        return dt.strftime("%b %d, %Y at %I:%M %p")
    except Exception:
        return raw

def format_datetime_range(start_raw: str, end_raw: str = None) -> str:
    try:
        start_clean = start_raw.split("[")[0].strip()
        start_dt = datetime.fromisoformat(start_clean)
        date_str = start_dt.strftime("%b %d, %Y")

        if end_raw:
            end_clean = end_raw.split("[")[0].strip()
            end_dt = datetime.fromisoformat(end_clean)

            if start_dt == end_dt:
                return f"{date_str} at {start_dt.strftime('%I:%M %p')}"
            elif start_dt.date() == end_dt.date():
                return f"{date_str} between {start_dt.strftime('%I:%M %p')} and {end_dt.strftime('%I:%M %p')}"
            else:
                return f"between {start_dt.strftime('%b %d, %Y %I:%M %p')} and {end_dt.strftime('%b %d, %Y %I:%M %p')}"
        else:
            return f"{date_str} at {start_dt.strftime('%I:%M %p')}"

    except Exception:
        return start_raw or "Unknown time"

def generate_outbound_call_summary(load_dto: Dict[str, Any], offer_dto: Dict[str, Any]) -> str:
    load_number = load_dto.get("loadNumber")
    equipment = load_dto.get("equipment", "").replace("_", " ").title()
    weight = load_dto.get("weight", 0)
    trip_type = load_dto.get("tripType", "N/A").replace("_", " ").title()
    carrier_type = load_dto.get("driverCombination", "").title()
    offer_min = offer_dto.get("offerPrice")
    offer_max = offer_dto.get("offerPriceMax")
    temperature_source = load_dto.get("temperatureSource")
    temperature = load_dto.get("temperature")
    reefer_mode = load_dto.get("reeferMode")

    summary_lines = [
        f"Load {load_number} is a {equipment} ({trip_type}) load requiring a {carrier_type} driver.",
        f"The total weight is {int(weight)} lbs.",
        f"The load pays {int(offer_min)} and can be negotiated between {int(offer_min)} and {int(offer_max)}"
    ]

    if equipment == "REEFER" and temperature_source == "LOAD" and temperature is not None:
        line = f"The temperature for this load is {temperature} degree"
        if reefer_mode == 2:
            line += " and reefer is to be run in cycle mode"
        else:
            line += " and reefer is to be run in continuous mode"

    if equipment == "REEFER" and temperature_source == "BOL":
        line = f"Temperature of the load will be in the BOL provided by customer"

        summary_lines.append(line)

    orders = load_dto.get("orders", [])
    all_commodities = set()

    if orders:
        waypoints = orders[0].get("waypoints", [])

        pick_count = 0
        drop_count = 0

        for wp in waypoints:
            sequence_type = wp.get("sequenceType", "").upper()
            if sequence_type == "PICK":
                pick_count += 1
                stop_label = f"Pick {pick_count}"
                start_time = wp.get("earliestPickupDateTime")
                end_time = wp.get("latestPickupDateTime")
            elif sequence_type == "DROP":
                drop_count += 1
                stop_label = f"Drop {drop_count}"
                start_time = wp.get("earliestDropoffDateTime")
                end_time = wp.get("latestDropoffDateTime")
            else:
                continue

            address = wp.get("addressDTO", {})
            location = f"{address.get('streetAddress', '')}, {address.get('city', '')}, {address.get('state', '')} {address.get('zip', '')}"
            appointment = format_datetime_range(start_time, end_time)

            commodities = wp.get("commodities", [])
            for c in commodities:
                name = c.get("name", "").strip()
                if name:
                    all_commodities.add(name)

            summary_lines.append(f"{stop_label} is at {location} on {appointment}.")

    if all_commodities:
        commodity_list = sorted(all_commodities)
        commodity_str = " and ".join(commodity_list) if len(commodity_list) <= 2 else ", ".join(commodity_list[:-1]) + ", and " + commodity_list[-1]
        summary_lines.append(f"This load contains {commodity_str}.")

    return "\n".join(summary_lines)

def generate_load_summary(load_dto: Dict[str, Any], offer_dto: Dict[str, Any]) -> str:
    load_number = load_dto.get("loadNumber")
    equipment = load_dto.get("equipment", "").replace("_", " ").title()
    weight = load_dto.get("weight", 0)
    trip_type = load_dto.get("tripType", "N/A").replace("_", " ").title()
    carrier_type = load_dto.get("driverCombination", "").title()
    offer_min = offer_dto.get("offerPrice")
    offer_max = offer_dto.get("offerPriceMax")
    temperature_source = load_dto.get("temperatureSource")
    temperature = load_dto.get("temperature")
    reefer_mode = load_dto.get("reeferMode")

    summary_lines = [
        f"Load {load_number} is a {equipment} ({trip_type}) load requiring a {carrier_type} driver.",
        f"The total weight is {int(weight)} lbs.",
        f"The load pays {int(offer_min)} and can be negotiated between {int(offer_min)} and {int(offer_max)}"
    ]

    if equipment == "REEFER" and temperature_source == "LOAD" and temperature is not None:
        line = f"The temperature for this load is {temperature} degree"
        if reefer_mode == 2:
            line += " and reefer is to be run in cycle mode"
        else:
            line += " and reefer is to be run in continuous mode"

    if equipment == "REEFER" and temperature_source == "BOL":
        line = f"Temperature of the load will be in the BOL provided by customer"

        summary_lines.append(line)

    orders = load_dto.get("orders", [])
    all_commodities = set()

    if orders:
        waypoints = orders[0].get("waypoints", [])

        pick_count = 0
        drop_count = 0

        for wp in waypoints:
            sequence_type = wp.get("sequenceType", "").upper()
            if sequence_type == "PICK":
                pick_count += 1
                stop_label = f"Pick {pick_count}"
                start_time = wp.get("earliestPickupDateTime")
                end_time = wp.get("latestPickupDateTime")
            elif sequence_type == "DROP":
                drop_count += 1
                stop_label = f"Drop {drop_count}"
                start_time = wp.get("earliestDropoffDateTime")
                end_time = wp.get("latestDropoffDateTime")
            else:
                continue

            address = wp.get("addressDTO", {})
            location = f"{address.get('streetAddress', '')}, {address.get('city', '')}, {address.get('state', '')} {address.get('zip', '')}"
            appointment = format_datetime_range(start_time, end_time)

            commodities = wp.get("commodities", [])
            for c in commodities:
                name = c.get("name", "").strip()
                if name:
                    all_commodities.add(name)

            summary_lines.append(f"{stop_label} is at {location} on {appointment}.")

    if all_commodities:
        commodity_list = sorted(all_commodities)
        commodity_str = " and ".join(commodity_list) if len(commodity_list) <= 2 else ", ".join(commodity_list[:-1]) + ", and " + commodity_list[-1]
        summary_lines.append(f"This load contains {commodity_str}.")

    return "\n".join(summary_lines)

def extract_origin_destination_from_waypoints(load_data: dict):
    orders = load_data.get("orders", [])
    if not orders:
        return None

    waypoints = orders[0].get("waypoints", [])
    if not waypoints:
        return None

    # Sort waypoints by sequenceNumber
    sorted_waypoints = sorted(waypoints, key=lambda wp: wp.get("sequenceNumber", 0))

    origin_wp = sorted_waypoints[0]
    destination_wp = sorted_waypoints[-1]

    origin_city = origin_wp["addressDTO"]["city"]
    origin_state = origin_wp["addressDTO"]["state"]

    destination_city = destination_wp["addressDTO"]["city"]
    destination_state = destination_wp["addressDTO"]["state"]

    return {
        "origin_city": origin_city,
        "origin_state": origin_state,
        "destination_city": destination_city,
        "destination_state": destination_state
    }