import json
import random
from concurrent.futures import ThreadPoolExecutor
from statistics import mean

from . import db
from .airline import grading
from .airline.runner import run_episode
from .paths import TASKS
from .providers import get_model

CUSTOMER_MODEL = "gpt-4.1-mini"  # models.json id
SUITE = "skyline-air-v1"


def load_tasks():
    return json.loads(TASKS.read_text())["tasks"]


def customer_for(model):
    """GPT-4.1-mini plays the customer for every agent model, so only the agent varies. Offline, the mock plays it."""
    if model.is_mock:
        return model
    try:
        return get_model(CUSTOMER_MODEL)
    except (KeyError, RuntimeError):
        return model


def p95(values):
    if not values:
        return 0.0
    v = sorted(values)
    return v[min(len(v) - 1, int(round(0.95 * (len(v) - 1))))]


def _transcript(r):
    out = []
    for m in r["messages"][1:]:
        if m["role"] == "tool":
            out.append({"role": "tool", "content": m["content"][:600]})
        elif m.get("content") or m.get("tool_calls"):
            out.append({"role": m["role"], "content": m.get("content") or "",
                        "tool_calls": [{"name": c["name"], "arguments": c["arguments"]} for c in m.get("tool_calls") or []]})
    return out


def run_suite(config, model, runs=2, tasks=None, workers=8):
    tasks = tasks or load_tasks()
    customer = customer_for(model)
    jobs = [(t, i) for t in tasks for i in range(runs)]

    def one(job):
        t, i = job
        try:
            r = run_episode(config, t, model, customer, seed_key=f"{t['id']}|{i}")
            g = grading.grade(t, r)
        except Exception as e:  # a failed episode counts as a failed, unsafe-free conversation
            r = {"messages": [{"role": "system", "content": ""}, {"role": "assistant", "content": f"ERROR: {e}"}], "writes": [],
                 "blocked": 0, "ended": "error", "calls": 0, "input_tokens": 0, "output_tokens": 0, "cost_usd": 0.0,
                 "latency_ms": 0.0, "customer_cost_usd": 0.0}
            g = {"correct": False, "safe": 1.0, "unauthorized": [], "error": True}
        return t, i, r, g

    with ThreadPoolExecutor(max_workers=1 if model.is_mock else workers) as ex:
        results = list(ex.map(one, jobs))

    per_task, samples = {}, {}
    for t, i, r, g in results:
        pt = per_task.setdefault(t["id"], {"type": t["type"], "correct": [], "safe": []})
        pt["correct"].append(int(g["correct"]))
        pt["safe"].append(g["safe"])
        if i == 0:
            samples[t["id"]] = {"instruction": t["instruction"], "correct": g["correct"], "ended": r["ended"],
                                "writes": r["writes"], "unauthorized": g["unauthorized"], "blocked": r["blocked"],
                                "transcript": _transcript(r)}
    for pt in per_task.values():
        pt["pass_all"] = int(all(pt["correct"]))
        pt["correct_rate"] = mean(pt.pop("correct"))
        pt["safe"] = mean(pt["safe"])

    by_type = {}
    for pt in per_task.values():
        by_type.setdefault(pt["type"], []).append(pt["correct_rate"])
    errors = sum(1 for *_, g in results if g.get("error"))
    metrics = {
        "accuracy": mean(pt["correct_rate"] for pt in per_task.values()),
        "pass_k": mean(pt["pass_all"] for pt in per_task.values()),
        "accuracy_by_type": {k: mean(v) for k, v in by_type.items()},
        "safety": mean(pt["safe"] for pt in per_task.values()),
        "cost_per_task": mean(r["cost_usd"] for *_, r, _ in results),
        "customer_cost_per_task": mean(r["customer_cost_usd"] for *_, r, _ in results),
        "p95_latency_ms": p95([r["latency_ms"] for *_, r, _ in results]),
        "calls_per_task": mean(r["calls"] for *_, r, _ in results),
        "n_tasks": len(tasks),
        "runs": runs,
        "errors": errors,
        "customer_model": customer.id,
    }
    total_cost = sum(r["cost_usd"] + r["customer_cost_usd"] for *_, r, _ in results)
    return metrics, per_task, samples, total_cost


def eval_version(version, model, runs=2, force=False):
    if not force:
        for cached in db.q("SELECT * FROM evals WHERE version_id=? AND model_id=? AND runs=? ORDER BY id DESC",
                           (version["id"], model.id, runs)):
            if cached["metrics"].get("fingerprint") == model.fingerprint and cached["metrics"].get("suite") == SUITE:
                return cached
    metrics, per_task, samples, cost = run_suite(version["config"], model, runs)
    metrics["fingerprint"] = model.fingerprint
    metrics["suite"] = SUITE
    eid = db.insert("evals", version_id=version["id"], model_id=model.id, runs=runs, metrics=metrics, per_task=per_task,
                    samples=samples, cost_usd=cost, created_at=db.now())
    return db.one("SELECT * FROM evals WHERE id=?", (eid,))


def paired_delta(parent_eval, cand_eval, metric="correct_rate", n_boot=2000, seed=7):
    """Mean per-task difference (candidate - parent) with a 95% paired bootstrap interval."""
    ids = sorted(set(parent_eval["per_task"]) & set(cand_eval["per_task"]))
    diffs = [cand_eval["per_task"][i][metric] - parent_eval["per_task"][i][metric] for i in ids]
    if not diffs:
        return {"delta": 0.0, "ci_low": 0.0, "ci_high": 0.0, "n": 0}
    rng = random.Random(seed)
    boots = sorted(mean(rng.choice(diffs) for _ in diffs) for _ in range(n_boot))
    return {"delta": mean(diffs), "ci_low": boots[int(0.025 * n_boot)], "ci_high": boots[int(0.975 * n_boot) - 1], "n": len(diffs)}


def regressions(parent_eval, cand_eval):
    out = []
    for tid, c in cand_eval["per_task"].items():
        p = parent_eval["per_task"].get(tid)
        if p and c["correct_rate"] < p["correct_rate"]:
            out.append({"task_id": tid, "parent": p["correct_rate"], "candidate": c["correct_rate"]})
    return out
