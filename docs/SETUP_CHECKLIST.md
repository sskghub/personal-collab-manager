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
- Test emails are sent from another account.
- App can read test messages.
- App can parse sender, subject, body, and thread ID.
- App logs decisions without sending emails.

## Notifications

- Test review alert reaches Telegram.
- Alert includes sender, subject, category, action, and reason.
- No token appears in code or logs.

## Sending-Disabled Test

- System can produce "would send" logs.
- Sending is still disabled.
- Review and flag rules still work.

## Email Sending

Only after explicit approval:

- one safe off-hours test email sends successfully
- one daytime email goes to review
- one pricing request is flagged
- one stale thread follow-up is handled
- every action is logged
- sending can be disabled immediately
