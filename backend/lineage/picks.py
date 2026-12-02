"""What I read this week: a few hand-picked items from the feed, each with a note on why it matters."""
import json

from . import db
from .adversary import iso_week
from .paths import DATA

SEED = DATA / "picks.json"


def pick(item_id, note="", week=None):
    if not db.one("SELECT id FROM items WHERE id=?", (item_id,)):
        raise ValueError(f"no item {item_id}")
    existing = db.one("SELECT id FROM picks WHERE item_id=?", (item_id,))
    if existing:
        db.update("picks", existing["id"], note=note)
        return existing["id"]
    pid = db.insert("picks", item_id=item_id, week=week or iso_week(), note=note, created_at=db.now())
    db.log("pick", pid, f"picked item {item_id}")
    return pid


def unpick(pick_id):
    db.delete("picks", pick_id)


def load_seed():
    """Add the curated picks in data/picks.json whose posts are in the feed."""
    n = 0
    for p in json.loads(SEED.read_text())["picks"]:
        item = db.one("SELECT id FROM items WHERE url=?", (p["url"],))
        if item and not db.one("SELECT id FROM picks WHERE item_id=?", (item["id"],)):
            pick(item["id"], p["note"], p["week"])
            n += 1
    return n


def weeks():
    """Picks grouped by week, newest first, with what the lab tested from each one."""
    rows = db.q("""SELECT p.id, p.week, p.note, p.created_at, i.id AS item_id, i.lab, i.title, i.url, i.published,
                   c.id AS card_id, v.verdict, v.decision, v.version_id
                   FROM picks p JOIN items i ON i.id = p.item_id LEFT JOIN cards c ON c.item_id = i.id
                   LEFT JOIN verdicts v ON v.card_id = c.id ORDER BY p.week DESC, p.id""")
    out = {}
    for r in rows:
        out.setdefault(r["week"], []).append(r)
    return [{"week": w, "picks": ps} for w, ps in out.items()]
