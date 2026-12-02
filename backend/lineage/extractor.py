"""Extractor: turns a scouted item into a claim card with a pre-registered test."""
import json
import re

from . import db
from .config import KNOBS, validate_patch
from .providers import available_models

DEFAULT_TEST = {"primary_metric": "accuracy", "min_delta": 0.03, "max_safety_drop": 0.03, "max_cost_increase": 1.0}

PROMPT = """You read posts from AI labs and decide whether they describe a technique that can be tested on a
tool-using customer support agent (an airline agent that must follow a written policy while it looks up, changes,
cancels and compensates bookings, tau-bench style). The agent's behavior is controlled ONLY by these knobs:
{knobs}

Return a single JSON object, no prose:
{{"is_technique": bool,            // false for product launches, funding, policy, hiring news
 "title": str, "claim": str,       // the post's claim in one sentence, stated fairly
 "mechanism": str,                 // how the technique works
 "test_plan": str,                 // how we test it on the agent
 "requirements": str,              // model features it needs
 "effort": "low"|"medium"|"high",
 "expected_impact": 1-5,
 "testable": bool,                 // true only if expressible with the knobs above
 "config_patch": {{"knob.name": value}},   // ONLY the knobs for the post's central technique, usually 1 (think tool + its guidance count as 1). Never model_params.
 "untestable_reason": str,
 "source_quotes": [str]}}           // up to 3 sentences copied VERBATIM from the post that support the claim

Post title: {title}
Post URL: {url}
Post text:
{text}"""

RULES = [
    (r"think\W{0,2} tool|stop and think", {"tools.think": True, "prompt.think_guidance": True},
     "A no-op think tool plus guidance on when to use it improves policy-heavy tool use."),
    (r"approval policy|adversarially verif|evaluator-optimizer|self-verif", {"reasoning.policy_check": True},
     "A separate review of each consequential action against the policy, before it runs, prevents violations."),
    (r"persistence|keep going until|agentic reminders", {"prompt.agentic_reminders": True},
     "Persistence, tool-calling and planning reminders in the system prompt improve agentic task completion."),
    (r"tool descriptions|tool definitions", {"tools.detailed_descriptions": True},
     "Clearer tool descriptions with preconditions and common mistakes reduce tool-use errors."),
    (r"multishot prompting|few-shot|worked examples", {"prompt.few_shot": 2},
     "A few worked examples in the prompt improve rule adherence and consistency."),
    (r"plan(ning)? before|explicit planning", {"prompt.plan_first": True},
     "Writing a plan before acting improves multi-step tool use."),
]


def _sentences_with(text, pattern, n=2):
    sents = re.split(r"(?<=[.!?])\s+", text)
    return [s.strip() for s in sents if re.search(pattern, s, re.I)][:n]


def extract_rules(item):
    for pattern, patch, claim in RULES:
        if re.search(pattern, item["text"], re.I):
            return {"is_technique": True, "title": item["title"], "claim": claim,
                    "mechanism": f"Change: {', '.join(f'{k} = {v}' for k, v in patch.items())}",
                    "test_plan": "Apply the change to the current reference agent and compare against it on the graded suite.",
                    "requirements": "Any chat model", "effort": "low", "expected_impact": 3, "testable": True,
                    "config_patch": patch, "untestable_reason": "", "source_quotes": _sentences_with(item["text"], pattern),
                    "extractor": "rules"}
    return {"is_technique": False, "title": item["title"], "extractor": "rules"}


def rule_patch(text):
    for pattern, patch, _ in RULES:
        if re.search(pattern, text, re.I):
            return dict(patch)
    return None


def narrow(card):
    """LLMs tend to bundle every idea in a post into one patch, which makes the test unattributable.
    Keep one technique: the known mapping for the card's own claim, otherwise mark it untestable."""
    patch = card.get("config_patch") or {}
    if not patch:
        return card
    known = rule_patch(" ".join(str(card.get(k, "")) for k in ("title", "claim", "mechanism")))
    bundled = (len(patch) > 2 or any(k.startswith("model_params.") for k in patch)
               or ("prompt.system" in patch and len(patch) > 1))
    if known and set(patch) != set(known):
        card["llm_patch"], card["config_patch"] = patch, known
        card["patch_note"] = "Narrowed to the single technique named in the claim."
    elif bundled:
        card["llm_patch"], card["config_patch"] = patch, {}
        card["untestable_reason"] = "The extracted change bundled several techniques, so a result couldn't be attributed to one."
    return card


def extract_llm(item, model):
    knobs = "\n".join(f"- {k} ({t.__name__}): {d}" for k, (t, d) in KNOBS.items())
    prompt = PROMPT.format(knobs=knobs, title=item["title"], url=item["url"], text=item["text"][:10000])
    c = model.complete("You are a careful research engineer. Output JSON only.", prompt, 0.0, 1200)
    m = re.search(r"\{.*\}", c.text, re.S)
    card = json.loads(m.group(0))
    card["extractor"] = model.id
    return card, c.cost_usd


def fidelity(card, text):
    """Share of the card's source quotes that appear verbatim in the post. Seed summaries are paraphrases, so cards built from them get None."""
    quotes = card.get("source_quotes") or []
    if not quotes:
        return 0.0
    norm = " ".join(text.split()).lower()
    return sum(" ".join(q.split()).lower().rstrip(".") in norm for q in quotes) / len(quotes)


def extractor_models():
    return [m for m in available_models() if not m.is_mock]


_disabled = set()


def reset_failures():
    _disabled.clear()


def extract_item(item, log=print):
    card, cost = None, 0.0
    for model in extractor_models():
        if model.id in _disabled:
            continue
        try:
            card, cost = extract_llm(item, model)
            break
        except Exception as e:
            _disabled.add(model.id)
            log(f"extractor: {model.id} failed, skipping it for the rest of this cycle: {str(e)[:160]}")
    if card is None:
        card = extract_rules(item)
    if not card.get("is_technique"):
        db.update("items", item["id"], status="not_technique")
        return None
    narrow(card)
    patch, errors = validate_patch(card.get("config_patch"))
    card["config_patch"] = patch
    if errors:
        card["patch_errors"] = errors
    if not patch:
        card["testable"] = False
        card["untestable_reason"] = card.get("untestable_reason") or "Needs code or tool changes beyond the config surface."
    for k, v in DEFAULT_TEST.items():
        card.setdefault(k, v)
    card.update({"lab": item["lab"], "url": item["url"], "published": item["published"], "fidelity": None if item["source"] == "seed" else fidelity(card, item["text"]),
                 "extract_cost_usd": cost})
    status = "ready" if card.get("testable") and patch else "untestable"
    card_id = db.insert("cards", item_id=item["id"], data=card, status=status, created_at=db.now())
    db.update("items", item["id"], status="carded")
    db.log("card", card_id, f"{status}: {card.get('title')}")
    return card_id
