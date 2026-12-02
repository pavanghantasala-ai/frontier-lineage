"""Rebuild what the agent has learned from tool results, in the shape the policy rules expect. Records keep the
state they had when first retrieved, so a rebooking doesn't erase the cancelled flight it replaced."""
import json


def collect(messages):
    facts = {"users": {}, "reservations": {}, "status": {}, "routes": {}}
    for m in messages:
        if m["role"] != "tool":
            continue
        try:
            data = json.loads(m["content"])
        except (TypeError, json.JSONDecodeError):
            continue
        for d in data if isinstance(data, list) else [data]:
            if not isinstance(d, dict):
                continue
            if "membership" in d:
                facts["users"].setdefault(d["user_id"], d)
            elif "reservation_id" in d and "flights" in d:
                facts["reservations"].setdefault(d["reservation_id"], d)
            elif "flight_number" in d and "status" in d:
                k = f"{d['flight_number']}|{d['date']}"
                facts["status"][k] = d["status"]
                facts["routes"][k] = (d["origin"], d["destination"])
    return facts
