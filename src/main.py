from __future__ import annotations

import json
from pathlib import Path

from src.classify import classify_email
from src.decide import decide_action
from src.log_store import write_email_log


def process_emails(sample_path: str = "sample_emails.json") -> list[dict]:
    emails = json.loads(Path(sample_path).read_text(encoding="utf-8"))
    rows = []

    for email in emails:
        category, classification_reason = classify_email(email)
        decision = decide_action(email, category)
        rows.append(
            {
                "email_id": email.get("email_id", ""),
                "sender": email.get("sender", ""),
                "subject": email.get("subject", ""),
                "category": category,
                "action": decision["action"],
                "reason": f"{classification_reason}; {decision['reason']}",
                "draft_reply": decision["draft_reply"],
            }
        )

    return rows


def main() -> None:
    rows = process_emails()
    output_path = write_email_log(rows)

    print(f"Processed {len(rows)} sample emails")
    print(f"Wrote {output_path}")
    print()
    for row in rows:
        print(f"- {row['email_id']}: {row['category']} -> {row['action']}")


if __name__ == "__main__":
    main()
