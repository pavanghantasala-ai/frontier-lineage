"""The human gate. Agents draft, implement and evaluate; only a person publishes verdicts and promotes versions."""
from . import db, lineage_store


def decide(verdict_id, action, note=""):
    v = db.one("SELECT * FROM verdicts WHERE id=?", (verdict_id,))
    if v is None:
        raise ValueError("verdict not found")
    if v["decision"]:
        raise ValueError(f"verdict already {v['decision']}")
    if action == "promote":
        old = lineage_store.reference()
        if v["parent_id"] != old["id"]:
            raise ValueError("the reference changed since this was tested; re-test it against the current reference")
        _swap_reference(old, v["version_id"])
        _requeue_stale(old["id"], verdict_id)
        db.update("verdicts", verdict_id, published=1, decision="promoted", decided_at=db.now())
    elif action == "publish":
        db.update("versions", v["version_id"], status="archived")
        db.update("verdicts", verdict_id, published=1, decision="published", decided_at=db.now())
    elif action == "discard":
        db.update("versions", v["version_id"], status="discarded")
        db.update("verdicts", verdict_id, published=0, decision="discarded", decided_at=db.now())
    else:
        raise ValueError(f"unknown action {action}")
    db.log("decision", verdict_id, f"{action}: {note}".strip(": "))


def _swap_reference(old, new_id):
    """Activate the new reference before retiring the old, so there is never a moment with none."""
    db.update("versions", new_id, status="reference", promoted_at=db.now())
    db.update("versions", old["id"], status="retired")


def _requeue_stale(old_ref_id, promoted_verdict_id):
    """Other undecided candidates were tested against the retired reference: supersede them and requeue their cards."""
    for s in db.q("SELECT * FROM verdicts WHERE decision IS NULL AND parent_id=? AND id!=?", (old_ref_id, promoted_verdict_id)):
        db.update("verdicts", s["id"], decision="superseded", decided_at=db.now())
        db.update("versions", s["version_id"], status="superseded")
        db.update("cards", s["card_id"], status="ready")


def rollback(version_id, note=""):
    target = lineage_store.get(version_id)
    if target is None or not target["promoted_at"]:
        raise ValueError("can only roll back to a version that was the reference before")
    old = lineage_store.reference()
    if old["id"] == version_id:
        raise ValueError(f"{target['label']} is already the reference")
    _swap_reference(old, version_id)
    db.log("rollback", version_id, f"reference {old['label']} -> {target['label']}. {note}".strip())
