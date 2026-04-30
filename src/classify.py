from __future__ import annotations


def classify_email(email: dict) -> tuple[str, str]:
    """Classify a sample email with simple local rules.

    This is intentionally boring and inspectable. Replace it with an LLM later
    only after the local decision rules are proven.
    """
    subject = (email.get("subject") or "").lower()
    body = (email.get("body") or "").lower()
    text = f"{subject} {body}"

    if _contains_any(text, ("dear influencer", "exposure", "creator network", "thousands of creators")):
        return "spam_or_irrelevant", "generic creator blast"

    if _contains_any(text, ("developer role", "interview", "full-time", "hiring", "job")):
        return "job_or_hiring", "job or hiring message"

    if _contains_any(text, ("support", "help me", "bug", "issue with")):
        return "support", "support request"

    if email.get("we_spoke_last") and int(email.get("last_outbound_days_ago") or 0) >= 3:
        return "follow_up_needed", "previous outbound message is stale"

    if _contains_any(text, ("rate card", "pricing", "how much", "rates", "audience insights", "media kit")):
        return "pricing_question", "pricing or media kit requested"

    if _contains_any(text, ("paid collaboration", "sponsor", "sponsored", "collaboration", "partnership")):
        if len(body.split()) < 10:
            return "unclear", "collab message is too vague"
        return "paid_collab", "clear collaboration message"

    if _contains_any(text, ("gift", "free product", "barter", "product review")):
        return "product_gifting", "product gifting or barter"

    return "unclear", "not enough signal"


def _contains_any(text: str, needles: tuple[str, ...]) -> bool:
    return any(needle in text for needle in needles)
