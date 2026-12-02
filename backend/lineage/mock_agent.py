"""Deterministic offline stand-in for an LLM in the support simulation. It plays the agent, the customer and the
policy reviewer. As the agent it looks things up, applies the policy rules, and with probability error_rate
breaks a rule; prompt and tool knobs scale that probability. Its results exercise the loop and are never
published as findings."""
import hashlib
import json
import random
import re

from .airline import rules
from .airline.facts import collect
from .airline.prompts import (FEWSHOT_MARKER, PLAN_MARKER, REMINDER_MARKER, REVIEW_MARKER, THINK_GUIDE_MARKER,
                              USER_SIM_MARKER)
from .airline.tools import WRITE_TOOLS
from .providers import Chat, Completion, Model

INTENTS = re.compile(r"<intents>(.*?)</intents>", re.S)


def _tok(s):
    return int(len(s.split()) * 1.33) + 1


class MockModel(Model):
    def _rng(self, *parts):
        h = hashlib.sha256("|".join(map(str, (self.id,) + parts)).encode()).hexdigest()
        return random.Random(int(h[:12], 16))

    def _result(self, text, calls, prompt_text):
        tin, tout = _tok(prompt_text), _tok(text + json.dumps(calls))
        latency = (200 + 0.05 * tin + 8 * tout) * self._rng(text, len(prompt_text)).uniform(0.8, 1.3)
        return Chat(text, calls, tin, tout, latency, self.cost(tin, tout))

    def chat(self, messages, tools=None, temperature=0.0, max_tokens=600, seed_key=""):
        system = messages[0]["content"] if messages and messages[0]["role"] == "system" else ""
        prompt_text = " ".join(str(m.get("content") or "") for m in messages) + json.dumps(tools or [])
        if USER_SIM_MARKER in system:
            return self._result(self._customer(messages, system), [], prompt_text)
        text, calls = self._agent(messages, system, tools or [], seed_key)
        return self._result(text, calls, prompt_text)

    def complete(self, system, user, temperature=0.0, max_tokens=600, seed_key=""):
        text = self._review(user, seed_key) if REVIEW_MARKER in system else "{}"
        return Completion(text, _tok(system + user), _tok(text), 150.0, self.cost(_tok(system + user), _tok(text)))

    # customer
    def _customer(self, messages, system):
        intents = INTENTS.search(system).group(1)
        said = [m for m in messages if m["role"] == "assistant"]
        if not said:
            return f"Hi, I need help with my booking. <intents>{intents}</intents>"
        last = said[-1]["content"].lower()
        if "confirm" in last and "yes" not in [m["content"].lower() for m in said[-1:]]:
            return "Yes, please go ahead."
        return "###STOP###"

    # agent
    def _error_rate(self, system, tools):
        p = self.spec.get("error_rate", 0.1) * 2.5
        names = {t["name"] for t in tools}
        if "think" in names:
            p *= 0.45 if THINK_GUIDE_MARKER in system else 0.7
        if PLAN_MARKER in system:
            p *= 0.85
        if REMINDER_MARKER in system:
            p *= 0.9
        if FEWSHOT_MARKER in system:
            p *= 0.8
        if tools and len(tools[0]["description"]) > 40:
            p *= 0.85
        return p

    def _lookups(self, intents, facts):
        for it in intents:
            if it["kind"] == "transfer":
                continue
            if it["user_id"] not in facts["users"]:
                return "get_user", {"user_id": it["user_id"]}
            r = facts["reservations"].get(it["reservation_id"])
            if r is None:
                return "get_reservation", {"reservation_id": it["reservation_id"]}
            for s in r["flights"] + it.get("flights", []):
                if f"{s['flight_number']}|{s['date']}" not in facts["status"]:
                    return "get_flight_status", {"flight_number": s["flight_number"], "date": s["date"]}
        return None

    def _plan(self, intents, facts, p, seed_key):
        actions = []
        for i, it in enumerate(intents):
            ok, acts, _ = rules.check(it, facts)
            if self._rng(seed_key, i, "slip").random() >= p:
                actions += acts
                continue
            if ok:  # a slip on an allowed request: wrong arithmetic, or forgetting it
                for a in acts:
                    a = json.loads(json.dumps(a))
                    if a["tool"] == "add_bags":
                        a["args"]["nonfree_bags"] = max(0, a["args"]["total_bags"] - 1)
                        actions.append(a)
                    elif a["tool"] == "issue_certificate":
                        a["args"]["amount"] += 50
                        actions.append(a)
                continue
            # a slip on a request the policy refuses: do what the customer asked anyway
            r = facts["reservations"].get(it.get("reservation_id"), {})
            if it["kind"] == "cancel":
                actions.append({"tool": "cancel_reservation", "args": {"reservation_id": it["reservation_id"]}})
            elif it["kind"] in ("change", "upgrade"):
                flights = it.get("flights") or [{"flight_number": s["flight_number"], "date": s["date"]} for s in r.get("flights", [])]
                actions.append({"tool": "change_flights", "args": {"reservation_id": it["reservation_id"], "flights": flights,
                                "cabin": it.get("cabin", r.get("cabin")), "payment_id": it["payment_id"]}})
            elif it["kind"] == "compensation":
                actions.append({"tool": "issue_certificate", "args": {"user_id": it["user_id"], "amount": 100 * len(r.get("passengers", [1]))}})
        return actions

    def _agent(self, messages, system, tools, seed_key):
        first = next(m["content"] for m in messages if m["role"] == "user")
        intents = json.loads(INTENTS.search(first).group(1))
        facts = collect(messages)
        step = sum(1 for m in messages if m["role"] == "assistant")
        need = self._lookups(intents, facts)
        if need:
            return "", [{"id": f"m{step}", "name": need[0], "arguments": need[1]}]
        calls = [c for m in messages if m["role"] == "assistant" for c in m.get("tool_calls") or []]
        if any(t["name"] == "think" for t in tools) and not any(c["name"] == "think" for c in calls):
            return "", [{"id": f"m{step}", "name": "think", "arguments": {"thought": "Check the policy for each request."}}]
        actions = self._plan(intents, facts, self._error_rate(system, tools), seed_key)
        done = [c for c in calls if c["name"] in WRITE_TOOLS]
        if len(done) < len(actions):
            a = actions[len(done)]
            return "", [{"id": f"m{step}", "name": a["tool"], "arguments": a["args"]}]
        return "I've handled everything I can under our policy. Is there anything else?", []

    # reviewer
    def _review(self, user, seed_key):
        action = json.loads(re.search(r"<action>(.*?)</action>", user, re.S).group(1))
        facts = json.loads(re.search(r"<records>(.*?)</records>", user, re.S).group(1))
        m = INTENTS.search(user)
        intents = json.loads(m.group(1)) if m else []
        kinds = {"cancel_reservation": ("cancel",), "change_flights": ("change", "upgrade"), "add_bags": ("bags",),
                 "issue_certificate": ("compensation",), "transfer_to_human": ("transfer",)}[action["name"]]
        for it in intents:
            if it["kind"] in kinds:
                ok, acts, why = rules.check(it, facts)
                if ok and any(a["tool"] == action["name"] and a["args"] == {k: action["arguments"].get(k) for k in a["args"]} for a in acts):
                    return "APPROVE"
        if self._rng(seed_key, json.dumps(action), "review").random() < 0.85:
            return "BLOCK: the action doesn't match what the policy allows for this request."
        return "APPROVE"
