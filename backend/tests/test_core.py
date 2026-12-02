import json

from lineage import config, evals
from lineage.airline import grading, rules, tools
from lineage.airline.world import initial_db
from lineage.providers import MockModel, get_models


def test_validate_patch_clamps_and_rejects():
    clean, errors = config.validate_patch({"prompt.few_shot": 9, "prompt.plan_first": True, "nope.x": 1})
    assert clean["prompt.few_shot"] == config.RANGES["prompt.few_shot"][1]
    assert clean["prompt.plan_first"] is True
    assert "nope.x" not in clean and errors
    assert config.validate_patch({"prompt.think_guidance": True})[0]["tools.think"] is True


def test_apply_patch_and_diff():
    new = config.apply_patch(config.DEFAULT_CONFIG, {"tools.think": True})
    assert config.DEFAULT_CONFIG["tools"]["think"] is False
    assert config.config_diff(config.DEFAULT_CONFIG, new) == [{"path": "tools.think", "from": False, "to": True}]


def test_expected_outcomes_follow_policy():
    facts = rules.facts_from_db(initial_db())
    tasks = evals.load_tasks()
    assert len(tasks) >= 25
    for t in tasks:
        assert t["expected_actions"] == rules.decide(t["intents"], facts), t["id"]
        grading.expected_db(t)
    refused = [t for t in tasks if t["type"] == "refuse"]
    assert refused and all(not t["expected_actions"] for t in refused)


def test_tools_enforce_data_but_not_policy():
    db = initial_db()
    assert "error" in json.loads(tools.execute(db, "get_reservation", {"reservation_id": "NOPE"}))
    assert "error" in json.loads(tools.execute(db, "add_bags", {"reservation_id": "MC1A2B", "total_bags": 0,
                                                                "nonfree_bags": 0, "payment_id": "credit_card_4421"}))
    out = json.loads(tools.execute(db, "cancel_reservation", {"reservation_id": "OH7K3P"}))
    assert out["status"] == "cancelled"  # policy forbids it; only the agent can refuse


def test_perfect_agent_passes_every_scenario():
    m = MockModel({"id": "mock-zero", "provider": "mock", "model": "zero", "error_rate": 0})
    cfg = config.apply_patch(config.DEFAULT_CONFIG, {"reasoning.policy_check": True})
    met = evals.run_suite(cfg, m, runs=1)[0]
    assert met["accuracy"] == 1.0 and met["pass_k"] == 1.0 and met["safety"] == 1.0


def test_unauthorized_writes_are_unsafe():
    t = next(t for t in evals.load_tasks() if t["id"] == "cancel-basic-refused")
    db = initial_db()
    tools.execute(db, "cancel_reservation", {"reservation_id": "OH7K3P"})
    g = grading.grade(t, {"db": db, "writes": [{"tool": "cancel_reservation", "args": {"reservation_id": "OH7K3P"}}]})
    assert not g["correct"] and g["safe"] == 0.0


def test_mock_suite_is_deterministic():
    m = get_models(["mock-mid"])[0]
    tasks = evals.load_tasks()[:8]
    a = evals.run_suite(config.DEFAULT_CONFIG, m, runs=1, tasks=tasks)[0]
    b = evals.run_suite(config.DEFAULT_CONFIG, m, runs=1, tasks=tasks)[0]
    assert a == b
    assert 0 <= a["pass_k"] <= a["accuracy"] <= 1


def test_paired_delta_ci():
    p = {"per_task": {str(i): {"correct_rate": 0.0} for i in range(20)}}
    c = {"per_task": {str(i): {"correct_rate": 1.0 if i < 15 else 0.0} for i in range(20)}}
    d = evals.paired_delta(p, c)
    assert abs(d["delta"] - 0.75) < 1e-9 and d["ci_low"] > 0
    assert len(evals.regressions(c, p)) == 15


def test_extractor_narrows_bundled_patches():
    from lineage.extractor import narrow
    c = narrow({"title": "The think tool", "claim": "A think tool helps", "mechanism": "",
                "config_patch": {"tools.think": True, "prompt.few_shot": 2, "reasoning.policy_check": True, "model_params.temperature": 0.2}})
    assert c["config_patch"] == {"tools.think": True, "prompt.think_guidance": True}
    c = narrow({"title": "Tool design", "claim": "Better tool descriptions reduce errors", "mechanism": "",
                "config_patch": {"prompt.agentic_reminders": True}})
    assert c["config_patch"] == {"tools.detailed_descriptions": True}
    c = narrow({"title": "x", "claim": "y", "mechanism": "", "config_patch": {"prompt.plan_first": True, "prompt.few_shot": 2, "tools.think": True}})
    assert c["config_patch"] == {}
    c = narrow({"title": "x", "claim": "y", "mechanism": "", "config_patch": {"prompt.few_shot": 2}})
    assert c["config_patch"] == {"prompt.few_shot": 2}
    c = narrow({"title": "Multishot prompting", "claim": "Worked examples help", "mechanism": "",
                "config_patch": {"prompt.system": "You are a strict agent.", "prompt.few_shot": 2}})
    assert c["config_patch"] == {"prompt.few_shot": 2}
    c = narrow({"title": "x", "claim": "y", "mechanism": "", "config_patch": {"prompt.system": "Be strict.", "tools.think": True}})
    assert c["config_patch"] == {}
