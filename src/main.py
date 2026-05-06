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


def _print_setup_roadmap() -> None:
    print()
    print("Setup roadmap (full detail: docs/END_TO_END_SETUP.md)")
    print("  0 Clone  1 Local demo  2 Modal dry run  3 Collab inbox")
    print("  4 Gmail read-only  5 Notifications  6 LLM (optional)")
    print("  7 Sending-disabled dry run  8 Real sending (explicit ENABLE_EMAIL_SEND=true)")
    print()


def _print_demo_table(rows: list[dict]) -> None:
    print("Demo output summary")
    print()
    w_id = max(len("Email"), max(len(r["email_id"]) for r in rows))
    w_cat = max(len("Category"), max(len(r["category"]) for r in rows))
    w_act = max(len("Action"), max(len(r["action"]) for r in rows))
    header = f"{'Email'.ljust(w_id)}  {'Category'.ljust(w_cat)}  {'Action'.ljust(w_act)}"
    print(header)
    print("-" * len(header))
    for r in rows:
        print(
            f"{r['email_id'].ljust(w_id)}  {r['category'].ljust(w_cat)}  {r['action'].ljust(w_act)}"
        )
    print()


def main() -> None:
    rows = process_emails()
    output_path = write_email_log(rows)

    print(f"Processed {len(rows)} sample emails")
    print(f"Wrote {output_path}")
    print()
    for row in rows:
        print(f"- {row['email_id']}: {row['category']} -> {row['action']}")

    _print_demo_table(rows)
    _print_setup_roadmap()
    print("Next step for integrations: docs/END_TO_END_SETUP.md")


if __name__ == "__main__":
    main()
