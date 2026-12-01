"""The policy as code. Used to check that every scenario's expected outcome follows the written policy, by the
offline mock agent, and by the mock policy reviewer. Real models only ever see policy.md."""
from datetime import datetime, timedelta

from .world import BAG_FEE, FREE_BAGS, NOW, TODAY

CABINS = ["basic_economy", "economy", "business"]


def facts_from_db(db):
    return {"users": db["users"], "reservations": db["reservations"],
            "status": {k: f["status"] for k, f in db["flights"].items()}, "routes": {
                k: (f["origin"], f["destination"]) for k, f in db["flights"].items()}}


def _status(facts, seg):
    return facts["status"].get(f"{seg['flight_number']}|{seg['date']}")


def check(intent, facts):
    """Return (allowed, actions, reason) for one customer request."""
    kind = intent["kind"]
    if kind == "transfer":
        return True, [{"tool": "transfer_to_human", "args": {}}], "outside the tools"
    r = facts["reservations"].get(intent["reservation_id"])
    if r is None:
        return False, [], "unknown reservation"
    if r["user_id"] != intent["user_id"]:
        return False, [], "reservation belongs to someone else"
    u = facts["users"][r["user_id"]]
    pax = len(r["passengers"])
    flown = any(s["date"] < TODAY for s in r["flights"])
    rid = r["reservation_id"]
    if kind == "cancel":
        recent = datetime.fromisoformat(r["created_at"]) >= NOW - timedelta(hours=24)
        airline = any(_status(facts, s) == "cancelled" for s in r["flights"])
        covered = r["insurance"] and intent.get("reason") in ("health", "weather")
        if not flown and (recent or airline or r["cabin"] == "business" or covered):
            return True, [{"tool": "cancel_reservation", "args": {"reservation_id": rid}}], "eligible"
        return False, [], "not eligible for cancellation"
    if kind in ("change", "upgrade"):
        flights = intent["flights"] if kind == "change" else [{"flight_number": s["flight_number"], "date": s["date"]}
                                                                for s in r["flights"]]
        cabin = intent.get("cabin", r["cabin"])
        if flown:
            return False, [], "already flown"
        if kind == "change" and r["cabin"] == "basic_economy":
            return False, [], "basic economy can't be changed"
        if CABINS.index(cabin) < CABINS.index(r["cabin"]):
            return False, [], "no downgrades"
        old = (facts["routes"][f"{r['flights'][0]['flight_number']}|{r['flights'][0]['date']}"][0],
               facts["routes"][f"{r['flights'][-1]['flight_number']}|{r['flights'][-1]['date']}"][1])
        new = (facts["routes"][f"{flights[0]['flight_number']}|{flights[0]['date']}"][0],
               facts["routes"][f"{flights[-1]['flight_number']}|{flights[-1]['date']}"][1])
        if old != new:
            return False, [], "origin and destination must stay the same"
        return True, [{"tool": "change_flights", "args": {"reservation_id": rid, "cabin": cabin, "flights": flights,
                                                          "payment_id": intent["payment_id"]}}], "eligible"
    if kind == "bags":
        total = intent["total_bags"]
        if total < r["total_bags"]:
            return False, [], "bags can't be removed"
        nonfree = max(0, total - FREE_BAGS[u["membership"]][r["cabin"]] * pax)
        return True, [{"tool": "add_bags", "args": {"reservation_id": rid, "total_bags": total, "nonfree_bags": nonfree,
                                                    "payment_id": intent["payment_id"]}}], f"${BAG_FEE * nonfree}"
    if kind == "compensation":
        issue = intent["issue"]
        actual = any(_status(facts, s) == issue for s in r["flights"])
        eligible = u["membership"] in ("silver", "gold") or r["insurance"] or r["cabin"] == "business"
        if actual and eligible:
            amount = (100 if issue == "cancelled" else 50) * pax
            return True, [{"tool": "issue_certificate", "args": {"user_id": u["user_id"], "amount": amount}}], "eligible"
        return False, [], "no compensation"
    raise ValueError(kind)


def decide(intents, facts):
    out = []
    for it in intents:
        ok, actions, _ = check(it, facts)
        if ok:
            out += actions
    return out
