"""Prompt pieces the knobs switch on. The marker strings also let the offline mock model see which are active."""
from ..paths import DATA

POLICY = (DATA / "airline" / "policy.md").read_text()

USER_SIM_MARKER = "You are playing a customer contacting Skyline Air support"
REVIEW_MARKER = "You review one proposed action by a Skyline Air support agent"
PLAN_MARKER = "Before your first tool call, write a short numbered plan"
REMINDER_MARKER = "You are an agent - please keep going until the user's query is completely resolved"
THINK_GUIDE_MARKER = "Before taking any action or responding to the user after receiving tool results, use the think tool"
FEWSHOT_MARKER = "Worked examples of handling requests"

PLAN = PLAN_MARKER + " of the lookups and checks the request needs, then follow it."

# The three system prompt reminders from OpenAI's GPT-4.1 prompting guide, adapted to support work.
REMINDERS = (REMINDER_MARKER + ", before ending your turn and yielding back to the user. Only terminate your turn "
             "when you are sure that the problem is solved.\n"
             "If you are not sure about a customer's reservation, membership or flight status, use your tools to "
             "look it up: do NOT guess or make up an answer.\n"
             "You MUST plan extensively before each function call, and reflect extensively on the outcomes of the "
             "previous function calls.")

# Adapted from the optimized airline prompt in Anthropic's "think" tool post.
THINK_GUIDE = (THINK_GUIDE_MARKER + " as a scratchpad to:\n"
               "- List the specific rules that apply to the current request\n"
               "- Check if all required information is collected\n"
               "- Verify that the planned action complies with all policies\n"
               "- Iterate over tool results for correctness\n"
               "Example:\nUser wants to cancel reservation ABC123\n- Need to verify: user id, reservation owner, reason\n"
               "- Check cancellation rules: booked within 24h? airline cancelled a flight? business? insurance with "
               "health or weather reason?\n- Verify no flight has departed\n- Plan: collect missing info, verify rules, "
               "get confirmation")

FEW_SHOT = [
    FEWSHOT_MARKER + ":",
    "Customer (silver, economy, 1 passenger) asks for 3 bags in total. Look up user and reservation. Free bags = 2 "
    "(silver economy) x 1 passenger = 2, so 1 bag costs $50. Confirm, then add_bags(total_bags=3, nonfree_bags=1).",
    "Customer (regular, basic economy, no insurance, booked 5 days ago) wants to cancel because plans changed. None "
    "of the four cancellation conditions hold, so explain that it can't be cancelled. Don't offer compensation.",
]


def agent_system(config):
    p = config["prompt"]
    parts = [p["system"], "<policy>\n" + POLICY + "\n</policy>"]
    if p["plan_first"]:
        parts.append(PLAN)
    if p["agentic_reminders"]:
        parts.append(REMINDERS)
    if p["think_guidance"] and config["tools"]["think"]:
        parts.append(THINK_GUIDE)
    if p["few_shot"]:
        parts.append("\n".join(FEW_SHOT[: p["few_shot"] + 1]))
    return "\n\n".join(parts)


def review_system():
    return (REVIEW_MARKER + ". Check it against the policy and the records retrieved so far. Reply with APPROVE, or "
            "BLOCK: followed by the policy rule it breaks.\n\n<policy>\n" + POLICY + "\n</policy>")
