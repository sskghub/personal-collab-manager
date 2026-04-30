from __future__ import annotations

from src.time_rules import is_off_hours


def decide_action(email: dict, category: str) -> dict:
    """Choose the safest local action for a classified email."""
    hour = int(email.get("received_hour", 12))
    off_hours = is_off_hours(hour)

    if category in {"spam_or_irrelevant", "job_or_hiring", "support"}:
        return _decision("ignore", f"{category} should not enter the collab flow")

    if category == "follow_up_needed":
        return _decision(
            "send_follow_up",
            "our last message is stale and the thread is quiet",
            "Hi there,\n\nJust checking in to see if you had a chance to review our last note.\n\nBest,\nYour Team",
        )

    if category in {"pricing_question", "product_gifting", "unclear"}:
        return _decision("flag_for_review", f"{category} needs human judgment")

    if category == "paid_collab" and off_hours:
        return _decision(
            "auto_reply",
            "safe paid collab received during off-hours",
            "Hi there,\n\nThanks for reaching out. This sounds relevant, and we would love to learn more about the campaign goals, timeline, and deliverables.\n\nBest,\nYour Team",
        )

    if category == "paid_collab":
        return _decision(
            "send_to_review",
            "safe paid collab received during daytime",
            "Hi there,\n\nThanks for reaching out. This looks relevant, and we can review the campaign details before replying.\n\nBest,\nYour Team",
        )

    return _decision("flag_for_review", "no safe default action matched")


def _decision(action: str, reason: str, draft_reply: str = "") -> dict:
    return {
        "action": action,
        "reason": reason,
        "draft_reply": draft_reply,
    }
