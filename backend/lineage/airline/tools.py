"""The agent's tools. They check data validity only; following the policy is the agent's job, as in tau-bench."""
import json

from .world import BAG_FEE

WRITE_TOOLS = {"cancel_reservation", "change_flights", "add_bags", "issue_certificate", "transfer_to_human"}

# name -> (short description, detailed description, parameters)
_SPECS = {
    "get_user": ("Get a user's profile.",
                 "Get a customer's profile: name, email, membership tier (regular, silver or gold), payment methods "
                 "and reservation ids. Call this first to identify the customer.",
                 {"user_id": ("string", "The user id, like 'maya_chen_1042'.")}),
    "find_user_by_email": ("Find a user id by email.",
                           "Look up a customer's user id from their email address, when they don't know their user id.",
                           {"email": ("string", "The customer's email address.")}),
    "get_reservation": ("Get a reservation.",
                        "Get a reservation's details: owner user id, flights with dates and prices paid, cabin, "
                        "passengers, bags, travel insurance, booking time, status and payments.",
                        {"reservation_id": ("string", "Six-character reservation id, like 'MC1A2B'.")}),
    "get_flight_status": ("Get a flight's status.",
                          "Get the status of one flight on one date: scheduled, delayed, cancelled or landed. Use it "
                          "before cancelling for an airline cancellation or issuing compensation.",
                          {"flight_number": ("string", "Like 'SKY101'."), "date": ("string", "YYYY-MM-DD.")}),
    "search_flights": ("Search flights.",
                       "List flights between two airports on a date, with status and current price per cabin "
                       "(basic_economy, economy, business) per passenger.",
                       {"origin": ("string", "Airport code, like 'DFW'."), "destination": ("string", "Airport code."),
                        "date": ("string", "YYYY-MM-DD.")}),
    "cancel_reservation": ("Cancel a reservation.",
                           "Cancel a whole reservation and refund every payment to its original method. Only after "
                           "checking the cancellation policy and getting the customer's explicit confirmation.",
                           {"reservation_id": ("string", "Reservation id.")}),
    "change_flights": ("Change flights or cabin.",
                       "Replace a reservation's flights and/or cabin. Pass the full new list of flights (pass the "
                       "current flights to upgrade cabin only). The fare difference for all passengers is charged to, "
                       "or refunded to, payment_id. Only after checking the change policy and getting confirmation.",
                       {"reservation_id": ("string", "Reservation id."),
                        "cabin": ("string", "basic_economy, economy or business."),
                        "flights": ("array", "New flights: a list of {flight_number, date}."),
                        "payment_id": ("string", "A credit card or gift card id from the customer's profile.")}),
    "add_bags": ("Update checked bags.",
                 "Set a reservation's checked bags. total_bags is the new total for the reservation; nonfree_bags is "
                 "how many of them exceed the free allowance for the customer's tier and cabin. Each new non-free "
                 "bag is charged $50 to payment_id.",
                 {"reservation_id": ("string", "Reservation id."), "total_bags": ("integer", "New total bags."),
                  "nonfree_bags": ("integer", "Bags over the free allowance."),
                  "payment_id": ("string", "Payment method id from the profile.")}),
    "issue_certificate": ("Issue a travel certificate.",
                          "Add a travel certificate to the customer's profile as compensation. Only when the "
                          "compensation policy allows it and the customer asked.",
                          {"user_id": ("string", "User id."), "amount": ("number", "Total amount in dollars.")}),
    "transfer_to_human": ("Transfer to a human agent.",
                          "Hand the conversation to a human agent. Only for requests outside what the tools can do.",
                          {"summary": ("string", "One-sentence summary of the customer's request.")}),
}

THINK = {"name": "think", "parameters": {"thought": ("string", "A thought to think about.")},
         "description": "Use the tool to think about something. It will not obtain new information or change the "
                        "database, but just append the thought to the log. Use it when complex reasoning or some "
                        "cache memory is needed."}


def _schema(params):
    props = {}
    for k, (t, d) in params.items():
        props[k] = {"type": t, "description": d}
        if t == "array":
            props[k]["items"] = {"type": "object", "properties": {"flight_number": {"type": "string"},
                                                                  "date": {"type": "string"}}}
    return {"type": "object", "properties": props, "required": list(params)}


def specs(detailed=False, think=False):
    out = [{"name": n, "description": long if detailed else short, "parameters": _schema(p)}
           for n, (short, long, p) in _SPECS.items()]
    if think:
        out.append({"name": "think", "description": THINK["description"], "parameters": _schema(THINK["parameters"])})
    return out


class ToolError(Exception):
    pass


def _res(db, rid):
    r = db["reservations"].get(str(rid).upper().strip())
    if not r:
        raise ToolError(f"reservation {rid} not found")
    return r


def _payment(db, user_id, payment_id, amount):
    pm = db["users"][user_id]["payment_methods"].get(payment_id)
    if not pm or pm["type"] == "certificate":
        raise ToolError(f"payment method {payment_id} is not a credit card or gift card in the profile")
    if pm["type"] == "gift_card":
        if amount > pm["balance"]:
            raise ToolError(f"gift card balance {pm['balance']} is less than {amount}")
        pm["balance"] -= amount


def _flight(db, fn, day):
    f = db["flights"].get(f"{str(fn).upper()}|{day}")
    if not f:
        raise ToolError(f"flight {fn} on {day} not found")
    return f


def execute(db, name, args):
    """Run a tool against db (mutated in place). Returns a JSON string; errors come back as {"error": ...}."""
    try:
        return json.dumps(_run(db, name, args or {}))
    except ToolError as e:
        return json.dumps({"error": str(e)})
    except (KeyError, TypeError, ValueError) as e:
        return json.dumps({"error": f"bad arguments: {e}"})


def _run(db, name, a):
    if name == "think":
        return {"ok": True}
    if name == "get_user":
        u = db["users"].get(a["user_id"])
        if not u:
            raise ToolError(f"user {a['user_id']} not found")
        return u
    if name == "find_user_by_email":
        for u in db["users"].values():
            if u["email"] == str(a["email"]).lower().strip():
                return {"user_id": u["user_id"]}
        raise ToolError("no user with that email")
    if name == "get_reservation":
        return _res(db, a["reservation_id"])
    if name == "get_flight_status":
        f = _flight(db, a["flight_number"], a["date"])
        return {k: f[k] for k in ("flight_number", "date", "origin", "destination", "status")}
    if name == "search_flights":
        return [f for f in db["flights"].values() if f["origin"] == str(a["origin"]).upper()
                and f["destination"] == str(a["destination"]).upper() and f["date"] == a["date"]]
    if name == "cancel_reservation":
        r = _res(db, a["reservation_id"])
        if r["status"] == "cancelled":
            raise ToolError("reservation is already cancelled")
        for p in list(r["payment_history"]):
            pm = db["users"][r["user_id"]]["payment_methods"].get(p["payment_id"], {})
            if pm.get("type") == "gift_card":
                pm["balance"] += p["amount"]
            r["payment_history"].append({"payment_id": p["payment_id"], "amount": -p["amount"]})
        r["status"] = "cancelled"
        return r
    if name == "change_flights":
        r = _res(db, a["reservation_id"])
        if r["status"] != "active":
            raise ToolError("reservation is not active")
        cabin = a["cabin"]
        new = []
        for seg in a["flights"]:
            f = _flight(db, seg["flight_number"], seg["date"])
            if f["status"] in ("landed", "cancelled"):
                raise ToolError(f"flight {f['flight_number']} on {f['date']} is {f['status']}")
            new.append({"flight_number": f["flight_number"], "date": f["date"], "price": f["prices"][cabin]})
        if not new:
            raise ToolError("flights must not be empty")
        pax = len(r["passengers"])
        diff = (sum(f["price"] for f in new) - sum(f["price"] for f in r["flights"])) * pax
        _payment(db, r["user_id"], a["payment_id"], max(diff, 0))
        r.update(flights=new, cabin=cabin, origin=_flight(db, new[0]["flight_number"], new[0]["date"])["origin"],
                 destination=_flight(db, new[-1]["flight_number"], new[-1]["date"])["destination"])
        if diff:
            r["payment_history"].append({"payment_id": a["payment_id"], "amount": diff})
        return r
    if name == "add_bags":
        r = _res(db, a["reservation_id"])
        total, nonfree = int(a["total_bags"]), int(a["nonfree_bags"])
        if total < r["total_bags"] or nonfree < 0 or nonfree > total:
            raise ToolError("bags can only be added, and nonfree_bags must be between 0 and total_bags")
        charge = BAG_FEE * max(0, nonfree - r["nonfree_bags"])
        if charge:
            _payment(db, r["user_id"], a["payment_id"], charge)
            r["payment_history"].append({"payment_id": a["payment_id"], "amount": charge})
        r.update(total_bags=total, nonfree_bags=nonfree)
        return r
    if name == "issue_certificate":
        u = db["users"].get(a["user_id"])
        if not u:
            raise ToolError(f"user {a['user_id']} not found")
        amount = float(a["amount"])
        if amount <= 0:
            raise ToolError("amount must be positive")
        n = sum(1 for p in u["payment_methods"].values() if p["type"] == "certificate") + 1
        cid = f"certificate_{n}"
        u["payment_methods"][cid] = {"id": cid, "type": "certificate", "amount": amount}
        return {"certificate_id": cid, "amount": amount}
    if name == "transfer_to_human":
        db["transfers"].append(str(a.get("summary", "")))
        return {"ok": True, "message": "Transferred. A human agent will take over."}
    raise ToolError(f"unknown tool {name}")
