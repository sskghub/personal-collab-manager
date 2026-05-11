# Setup Checklist

## Local Demo

- Tests pass:
  ```bash
  python3 -m unittest discover -s tests
  ```
- Demo runs:
  ```bash
  python3 -m src.main
  ```
- `output/email_log.csv` is created.
- Sample cases route correctly:
  - daytime collab -> `send_to_review`
  - off-hours collab -> `auto_reply`
  - pricing request -> `flag_for_review`
  - stale thread -> `send_follow_up`
  - spam/job/support -> `ignore`

## Modal Dry Run

- Modal setup is complete.
- `modal deploy modal_app.py` succeeds.
- `health` endpoint returns `status: ok`.
- `dry_run` returns `401` without auth.
- `dry_run` returns `dry_run_ok` with bearer auth.
- `ENABLE_EMAIL_SEND=false`.
- No Gmail, notification, Sheets, or LLM calls happen during `dry_run`.

## Gmail Read-Only

- Dedicated collab inbox is chosen.
- Google Sheet dashboard is created before connecting Gmail.
- Dashboard has a `mail_db` tab, unless you change `SHEET_TAB`.
- Header row matches the app columns:
  `email_id`, `from`, `subject`, `body_preview`, `category`, `sub_category`, `action`, `draft_reply`, `quoted_price`, `status`, `received_at`, `sent_at`, `thread_id`, `message_id_header`, `follow_up_count`, `last_follow_up_at`, `icp_score`, `icp_reason`.
- The Google account used for OAuth can edit the Sheet, or the Sheet is shared with that account.
- `SHEET_ID` and `SHEET_TAB` are configured in `.env` or Modal secrets.
- Test emails are sent from another account.
- App can read test messages.
- App can parse sender, subject, body, and thread ID.
- App logs decisions to the Sheet without sending emails.

## Notifications

- Test review alert reaches Telegram.
- Alert includes sender, subject, category, action, and reason.
- No token appears in code or logs.

## Sending-Disabled Test

- System can produce "would send" logs.
- Sending is still disabled.
- Review and flag rules still work.

## LLM Prompt Customization

This is required before enabling LLM replies.

- Creator name, niche, team signature, categories, escalation rules, and tone match your use case.
- Private pricing rules are configured through `PRICING_TABLE` in `.env` or Modal secrets, not committed to the repo.
- If you do not want the assistant to quote prices, pricing/media kit requests stay routed to review.
- Test prompts with fake emails before using real brand conversations.
- Risky, unclear, regulated, and high-value messages still go to human review.

## Email Sending

Only after explicit approval:

- one safe off-hours test email sends successfully
- one daytime email goes to review
- one pricing request is flagged
- one stale thread follow-up is handled
- every action is logged
- sending can be disabled immediately
