"""The reference support agent's behavior surface. Every technique the Replicator can test is a patch to this config."""
import copy

DEFAULT_CONFIG = {
    "prompt": {
        "system": "You are a customer support agent for Skyline Air. Help the customer using your tools, following the policy below.",
        "plan_first": False,
        "agentic_reminders": False,
        "think_guidance": False,
        "few_shot": 0,
    },
    "tools": {"think": False, "detailed_descriptions": False},
    "reasoning": {"policy_check": False},
    "model_params": {"temperature": 0.0, "max_tokens": 600},
}

KNOBS = {
    "prompt.system": (str, "The system prompt text."),
    "prompt.plan_first": (bool, "Write a short numbered plan of lookups and checks before the first tool call."),
    "prompt.agentic_reminders": (bool, "Add persistence, tool-calling and planning reminders to the system prompt (GPT-4.1 prompting guide)."),
    "prompt.think_guidance": (bool, "Add instructions and a worked example for when and how to use the think tool (needs tools.think)."),
    "prompt.few_shot": (int, "Number of worked policy examples (0-2) included in the prompt."),
    "tools.think": (bool, "Give the agent a 'think' tool: a no-op tool call where it can reason mid-task (Anthropic's think tool)."),
    "tools.detailed_descriptions": (bool, "Use longer tool descriptions that state preconditions, units and common mistakes."),
    "reasoning.policy_check": (bool, "Before any write action runs, a separate review call checks it against the policy and can block it."),
    "model_params.temperature": (float, "Sampling temperature (0-1)."),
    "model_params.max_tokens": (int, "Max output tokens per turn (100-2000)."),
}

RANGES = {
    "prompt.few_shot": (0, 2),
    "model_params.temperature": (0.0, 1.0),
    "model_params.max_tokens": (100, 2000),
}


def flatten(config, prefix=""):
    out = {}
    for k, v in config.items():
        key = f"{prefix}{k}"
        if isinstance(v, dict):
            out.update(flatten(v, key + "."))
        else:
            out[key] = v
    return out


def validate_patch(patch):
    """Return (clean_patch, errors). Patch is a flat {"section.knob": value} dict."""
    clean, errors = {}, []
    for key, value in (patch or {}).items():
        if key not in KNOBS:
            errors.append(f"unknown knob {key}")
            continue
        typ = KNOBS[key][0]
        try:
            value = typ(value) if typ is not bool else (value if isinstance(value, bool) else str(value).lower() == "true")
        except (TypeError, ValueError):
            errors.append(f"bad value for {key}: {value!r}")
            continue
        if key in RANGES:
            lo, hi = RANGES[key]
            value = max(lo, min(hi, value))
        clean[key] = value
    if clean.get("prompt.think_guidance"):
        clean.setdefault("tools.think", True)
    return clean, errors


def apply_patch(config, patch):
    new = copy.deepcopy(config)
    for key, value in patch.items():
        section, knob = key.split(".", 1)
        new.setdefault(section, {})[knob] = value
    return new


def config_diff(old, new):
    a, b = flatten(old), flatten(new)
    return [{"path": k, "from": a.get(k), "to": b.get(k)} for k in sorted(set(a) | set(b)) if a.get(k) != b.get(k)]
