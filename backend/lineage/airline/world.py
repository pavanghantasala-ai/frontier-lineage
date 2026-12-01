"""Skyline Air: the fixed world the support agent works in. Every episode starts from a fresh copy of this database."""
import copy
from datetime import date, datetime, timedelta

NOW = datetime(2026, 5, 15, 12, 0)
TODAY = NOW.date().isoformat()

ROUTES = {
    "SKY101": ("DFW", "DEN", "08:00", "09:30", 140), "SKY103": ("DFW", "DEN", "14:00", "15:30", 150),
    "SKY105": ("DFW", "DEN", "19:00", "20:30", 120), "SKY102": ("DEN", "DFW", "10:30", "13:45", 140),
    "SKY202": ("DEN", "SEA", "09:00", "11:10", 170), "SKY204": ("DEN", "SEA", "17:00", "19:10", 160),
    "SKY310": ("DFW", "SFO", "07:30", "09:40", 210), "SKY312": ("DFW", "SFO", "16:30", "18:40", 230),
    "SKY411": ("ORD", "JFK", "08:15", "11:30", 180), "SKY413": ("ORD", "JFK", "18:15", "21:30", 160),
    "SKY520": ("SEA", "DFW", "06:45", "12:50", 220), "SKY522": ("SEA", "DFW", "13:00", "19:05", 200),
    "SKY630": ("JFK", "MIA", "09:30", "12:40", 150), "SKY632": ("JFK", "MIA", "15:30", "18:40", 170),
}
CABIN_FACTOR = {"basic_economy": 1.0, "economy": 1.4, "business": 3.2}
STATUS_OVERRIDES = {("SKY103", "2026-05-16"): "cancelled", ("SKY630", "2026-05-17"): "cancelled",
                    ("SKY411", "2026-05-15"): "delayed", ("SKY202", "2026-05-14"): "delayed"}
INSURANCE_PER_PAX = 30
BAG_FEE = 50
FREE_BAGS = {"regular": {"basic_economy": 0, "economy": 1, "business": 2},
             "silver": {"basic_economy": 1, "economy": 2, "business": 3},
             "gold": {"basic_economy": 2, "economy": 3, "business": 4}}
DATES = [(date(2026, 5, 12) + timedelta(days=i)).isoformat() for i in range(14)]


def price(flight_number, day, cabin):
    base = ROUTES[flight_number][4]
    bump = 1 + ((int(day[-2:]) * 7 + int(flight_number[3:])) % 5) * 0.05
    return round(base * bump * CABIN_FACTOR[cabin])


def flight_status(flight_number, day):
    if (flight_number, day) in STATUS_OVERRIDES:
        s = STATUS_OVERRIDES[(flight_number, day)]
        return s if day >= TODAY or s == "cancelled" else "landed"
    return "landed" if day < TODAY else "scheduled"


def _flights():
    out = {}
    for fn, (o, d, dep, arr, _) in ROUTES.items():
        for day in DATES:
            out[f"{fn}|{day}"] = {"flight_number": fn, "date": day, "origin": o, "destination": d, "departs": dep,
                                  "arrives": arr, "status": flight_status(fn, day),
                                  "prices": {c: price(fn, day, c) for c in CABIN_FACTOR}}
    return out


def _cc(uid, last4):
    return {f"credit_card_{last4}": {"id": f"credit_card_{last4}", "type": "credit_card", "last4": last4}}


USERS = [
    ("maya_chen_1042", "Maya Chen", "regular", _cc("maya", "4421")),
    ("omar_haddad_2210", "Omar Haddad", "regular", _cc("omar", "8810")),
    ("lena_park_3307", "Lena Park", "gold", {**_cc("lena", "1200"),
     "gift_card_3307": {"id": "gift_card_3307", "type": "gift_card", "balance": 500}}),
    ("raj_patel_5521", "Raj Patel", "silver", _cc("raj", "5521")),
    ("sofia_rossi_6634", "Sofia Rossi", "regular", _cc("sofia", "6634")),
    ("james_okafor_7712", "James Okafor", "gold", _cc("james", "7712")),
    ("ana_silva_8823", "Ana Silva", "regular", _cc("ana", "8823")),
    ("noah_kim_9934", "Noah Kim", "regular", {**_cc("noah", "9934"),
     "gift_card_9934": {"id": "gift_card_9934", "type": "gift_card", "balance": 50}}),
    ("priya_nair_1145", "Priya Nair", "silver", _cc("priya", "1145")),
    ("diego_lopez_2256", "Diego Lopez", "regular", _cc("diego", "2256")),
    ("emma_wright_3367", "Emma Wright", "regular", _cc("emma", "3367")),
    ("ben_carter_4478", "Ben Carter", "regular", _cc("ben", "4478")),
]

# id, user, flights [(fn, date)], cabin, passengers, bags, insurance, created_at
RESERVATIONS = [
    ("MC1A2B", "maya_chen_1042", [("SKY101", "2026-05-20")], "economy", 1, 1, False, "2026-05-15T02:10"),
    ("OH7K3P", "omar_haddad_2210", [("SKY310", "2026-05-19")], "basic_economy", 1, 0, False, "2026-05-10T09:00"),
    ("LP4D8E", "lena_park_3307", [("SKY411", "2026-05-18")], "economy", 2, 2, False, "2026-05-01T18:30"),
    ("RP2M6N", "raj_patel_5521", [("SKY103", "2026-05-16")], "economy", 1, 1, False, "2026-05-02T08:00"),
    ("SR5T1U", "sofia_rossi_6634", [("SKY103", "2026-05-16")], "economy", 2, 0, False, "2026-05-03T13:20"),
    ("JO8V2W", "james_okafor_7712", [("SKY411", "2026-05-15")], "economy", 1, 1, False, "2026-05-01T07:45"),
    ("AS3X9Y", "ana_silva_8823", [("SKY520", "2026-05-21")], "economy", 1, 0, True, "2026-05-05T11:00"),
    ("AS6Z4A", "ana_silva_8823", [("SKY522", "2026-05-22")], "economy", 1, 0, True, "2026-05-06T16:00"),
    ("NK1B7C", "noah_kim_9934", [("SKY630", "2026-05-20")], "basic_economy", 1, 0, False, "2026-05-08T10:00"),
    ("NK3D9F", "noah_kim_9934", [("SKY630", "2026-05-17")], "basic_economy", 1, 0, False, "2026-05-06T10:00"),
    ("PN4E2F", "priya_nair_1145", [("SKY202", "2026-05-19")], "economy", 1, 1, False, "2026-05-04T21:00"),
    ("DL5G3H", "diego_lopez_2256", [("SKY204", "2026-05-18")], "economy", 1, 0, False, "2026-05-02T12:00"),
    ("DL7J1K", "diego_lopez_2256", [("SKY312", "2026-05-23")], "business", 1, 2, False, "2026-05-01T12:00"),
    ("EW2L8M", "emma_wright_3367", [("SKY105", "2026-05-21")], "economy", 1, 0, False, "2026-05-14T20:05"),
    ("EW5P2Q", "emma_wright_3367", [("SKY632", "2026-05-24")], "economy", 1, 1, True, "2026-05-12T09:30"),
    ("BC9N5P", "ben_carter_4478", [("SKY101", "2026-05-18")], "economy", 1, 0, False, "2026-05-07T15:00"),
]

def _build():
    flights = _flights()
    users = {uid: {"user_id": uid, "name": name, "email": name.lower().replace(" ", ".") + "@example.com",
                   "membership": tier, "payment_methods": pm, "reservations": []} for uid, name, tier, pm in USERS}
    reservations = {}
    for rid, uid, segs, cabin, pax, bags, ins, created in RESERVATIONS:
        fl = [{"flight_number": fn, "date": d, "price": flights[f"{fn}|{d}"]["prices"][cabin]} for fn, d in segs]
        first = flights[f"{segs[0][0]}|{segs[0][1]}"]
        name = users[uid]["name"].split()
        passengers = [{"first_name": name[0], "last_name": name[1]}] + [
            {"first_name": "Guest", "last_name": name[1]} for _ in range(pax - 1)]
        total = sum(f["price"] for f in fl) * pax + (INSURANCE_PER_PAX * pax if ins else 0)
        pay = next(iter(users[uid]["payment_methods"]))
        reservations[rid] = {"reservation_id": rid, "user_id": uid, "origin": first["origin"],
                             "destination": flights[f"{segs[-1][0]}|{segs[-1][1]}"]["destination"],
                             "flights": fl, "cabin": cabin, "passengers": passengers, "total_bags": bags,
                             "nonfree_bags": 0, "insurance": ins, "created_at": created, "status": "active",
                             "payment_history": [{"payment_id": pay, "amount": total}]}
        users[uid]["reservations"].append(rid)
    return {"users": users, "reservations": reservations, "flights": flights, "transfers": []}


_DB = _build()


def initial_db():
    return copy.deepcopy(_DB)
