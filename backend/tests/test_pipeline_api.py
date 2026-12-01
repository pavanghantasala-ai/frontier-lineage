from fastapi.testclient import TestClient

from lineage import adversary, pipeline


def _cycle():
    return pipeline.run_cycle(models=["mock-strong", "mock-mid", "mock-weak"], runs=1, max_cards=6, live=False, seeds=True)


def test_judge_thresholds():
    card = {"min_delta": 0.03}
    good = {"accuracy": {"delta": 0.1, "ci_low": 0.02}, "safety_delta": 0.0, "cost_increase": 0.1}
    weak = {"accuracy": {"delta": 0.05, "ci_low": -0.01}, "safety_delta": 0.0, "cost_increase": 0.1}
    bad = {"accuracy": {"delta": -0.05, "ci_low": -0.1}, "safety_delta": 0.0, "cost_increase": 0.1}
    assert adversary.judge(card, {"a": dict(good), "b": dict(good)})[0] == "Replicated"
    assert adversary.judge(card, {"a": dict(good), "b": dict(bad)})[0] == "Partial"
    assert adversary.judge(card, {"a": dict(weak), "b": dict(bad)})[0] == "Partial"
    assert adversary.judge(card, {"a": dict(bad), "b": dict(bad)})[0] == "Didn't hold"
    costly = dict(good, cost_increase=5.0)
    assert adversary.judge(card, {"a": costly, "b": dict(costly)})[0] == "Didn't hold"


def test_write_actions_need_operator(monkeypatch):
    from lineage.api import app
    with TestClient(app) as client:
        assert client.post("/api/rollback", json={"version_id": 1}).status_code == 403
        monkeypatch.setenv("LINEAGE_ADMIN_TOKEN", "t0ken")
        assert client.post("/api/cycle", json={}, headers={"X-Admin-Token": "wrong"}).status_code == 401
        assert client.get("/api/status").status_code == 200


def test_full_loop_and_human_gate(monkeypatch):
    monkeypatch.setenv("LINEAGE_ADMIN_TOKEN", "t0ken")
    from lineage.api import app
    with TestClient(app, headers={"X-Admin-Token": "t0ken"}) as client:
        _cycle()
        diff = client.get("/api/diff").json()
        assert len(diff["shipped"]) >= 6
        assert diff["pending"], "cycle should produce verdicts awaiting a human"
        assert client.get("/api/scoreboard").json() == []

        v = diff["pending"][0]
        assert client.post(f"/api/verdicts/{v['verdict_id']}/decision", json={"action": "publish"}).status_code == 200
        assert len(client.get("/api/scoreboard").json()) == 1
        assert client.post(f"/api/verdicts/{v['verdict_id']}/decision", json={"action": "bogus"}).status_code == 400

        rep = [x for x in client.get("/api/diff").json()["pending"] if x["verdict"] == "Replicated"]
        if rep:
            r = client.post(f"/api/verdicts/{rep[0]['verdict_id']}/decision", json={"action": "promote"})
            assert r.status_code == 200
            status = client.get("/api/status").json()
            assert status["reference"] != "v0"
            assert client.post("/api/rollback", json={"version_id": 1}).status_code == 200
            assert client.get("/api/status").json()["reference"] == "v0"

        md = client.get("/api/diff/markdown").text
        assert "Frontier Diff" in md
        assert client.get("/api/ledger").json()


def test_public_export_is_read_only_snapshot(tmp_path):
    import json
    from lineage import db, export
    _cycle()
    db.conn().execute("UPDATE items SET text = 'FULL ARTICLE BODY'"); db.conn().commit()
    db.log("decision", 1, "publish: SECRET OPERATOR NOTE")
    out = export.export(tmp_path / "data")
    status = json.loads((out / "status.json").read_text())
    assert status["cycle"]["log"] == [] and {m["id"] for m in status["models"]} <= {"mock-strong", "mock-mid", "mock-weak"}
    card_files = list((out / "cards").glob("*.json"))
    assert card_files and all("FULL ARTICLE BODY" not in f.read_text() for f in card_files)
    assert "FULL ARTICLE BODY" not in (out / "items.json").read_text()
    assert "SECRET OPERATOR NOTE" not in (out / "ledger.json").read_text()
    for name in ("diff", "scoreboard", "versions", "ledger"):
        assert (out / f"{name}.json").exists()


def test_undecided_verdicts_stay_in_review_queue():
    from lineage import db, frontier_diff
    _cycle()
    db.conn().execute("UPDATE verdicts SET created_at = '2020-01-06T00:00:00+00:00'"); db.conn().commit()
    d = frontier_diff.build()
    assert d["pending"] and not d["didnt_hold"] + d["partial"] + d["replicated"]


def test_mock_runs_are_not_billable():
    from lineage.adversary import spend_this_week
    _cycle()
    assert spend_this_week() == 0


def test_fetcher_refuses_private_addresses():
    import pytest
    from lineage import scout
    with pytest.raises(ValueError):
        scout.ingest_url("http://127.0.0.1:9/admin")


def test_seed_cards_do_not_claim_verbatim_fidelity():
    from lineage import db
    _cycle()
    cards = [c["data"] for c in db.q("SELECT data FROM cards")]
    assert cards and all(c["fidelity"] is None for c in cards)


def test_promotion_and_rollback_keep_one_reference():
    import pytest
    from lineage import db, decisions, lineage_store
    _cycle()
    vs = db.q("SELECT * FROM verdicts ORDER BY id")
    ref = lineage_store.reference()
    decisions.decide(vs[0]["id"], "promote")
    with pytest.raises(ValueError):
        decisions.decide(vs[0]["id"], "promote")
    stale = next((v for v in vs[1:] if v["parent_id"] == ref["id"]), None)
    if stale:
        with pytest.raises(ValueError):
            decisions.decide(stale["id"], "promote")
    decisions.rollback(ref["id"])
    with pytest.raises(ValueError):
        decisions.rollback(ref["id"])
    assert len(db.q("SELECT id FROM versions WHERE status='reference'")) == 1


def test_promotion_requeues_candidates_tested_on_old_reference():
    from lineage import db, decisions, lineage_store
    _cycle()
    ref = lineage_store.reference()
    vs = [v for v in db.q("SELECT * FROM verdicts ORDER BY id") if v["parent_id"] == ref["id"]]
    decisions.decide(vs[0]["id"], "promote")
    for s in vs[1:]:
        assert db.one("SELECT decision FROM verdicts WHERE id=?", (s["id"],))["decision"] == "superseded"
        assert db.one("SELECT status FROM cards WHERE id=?", (s["card_id"],))["status"] == "ready"
        assert lineage_store.replicate(s["card_id"]) is not None or db.one("SELECT status FROM cards WHERE id=?", (s["card_id"],))["status"] == "already_in_reference"


def test_picks_flow(monkeypatch):
    monkeypatch.setenv("LINEAGE_ADMIN_TOKEN", "t0ken")
    from lineage import scout
    from lineage.api import app
    scout.scout_seeds()
    with TestClient(app) as client:
        item = client.get("/api/items").json()[0]
        assert client.post("/api/picks", json={"item_id": item["id"], "note": "x"}).status_code == 401
        auth = {"X-Admin-Token": "t0ken"}
        assert client.post("/api/picks", json={"item_id": item["id"], "note": "why"}, headers=auth).status_code == 200
        weeks = client.get("/api/picks").json()
        assert weeks[0]["picks"][0]["note"] == "why"
        assert client.delete(f"/api/picks/{weeks[0]['picks'][0]['id']}", headers=auth).status_code == 200
        assert client.get("/api/picks").json() == []
    from lineage import picks
    assert picks.load_seed() == 3
