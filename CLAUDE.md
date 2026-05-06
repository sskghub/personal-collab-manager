# Personal Collab Manager

## Purpose

Build an email assistant that helps creators, freelancers, and founders manage collaboration messages and follow-ups.

Start with sample emails, then connect the Modal app in stages.

## Architecture

```text
sample_emails.json
  -> classifier
  -> time-aware decision engine
  -> draft/follow-up decision
  -> output/email_log.csv

modal_app.py
  -> Gmail inbox fetch
  -> company reputation lookup
  -> LLM classification and draft generation
  -> Google Sheets audit log
  -> Telegram review buttons
  -> daytime review / off-hours safe send
  -> follow-up nudges and stale draft reminders
```

`modal_app.py` must stay generic and secret-free.

## Safety Rules

- Start with sample data only.
- Do not send real emails.
- Do not connect Gmail yet.
- Do not use real API keys.
- Never create or print secrets.
- Never hardcode tokens, OAuth credentials, Sheet IDs, or webhook URLs.
- Model provider, base URL, model name, and API key must come from environment variables.
- Sending replies must be the final integration step.
- `ENABLE_EMAIL_SEND` must stay `false` until the user explicitly enables sending.
- Risky messages must be flagged for review.
- Daytime messages should go to review first.
- Off-hours messages can auto-reply only when no escalation rule is triggered.
- Telegram Send/Edit/Ignore buttons must not bypass the `ENABLE_EMAIL_SEND` guard.

## Email Categories

- `paid_collab`
- `product_gifting`
- `pricing_question`
- `follow_up_needed`
- `job_or_hiring`
- `support`
- `spam_or_irrelevant`
- `unclear`

## Actions

- `send_to_review`
- `auto_reply`
- `send_follow_up`
- `flag_for_review`
- `ignore`

## Data Model

Each email should include:

- `email_id`
- `sender`
- `subject`
- `body`
- `thread_id`
- `received_hour`
- `we_spoke_last`
- `last_outbound_days_ago`

Each output row should include:

- `email_id`
- `category`
- `action`
- `reason`
- `draft_reply`

## Decision Rules

- Spam or irrelevant messages -> `ignore`
- Job or support messages -> `ignore`
- Pricing or media kit requests -> `flag_for_review`
- Unclear collaboration requests -> `flag_for_review`
- If `we_spoke_last` is true and `last_outbound_days_ago >= 3` -> `send_follow_up`
- Safe paid collaboration during daytime -> `send_to_review`
- Safe paid collaboration during off-hours -> `auto_reply`

Off-hours means 10 PM to 6 AM local time.

## First Build

Use `sample_emails.json`.

Run:

```bash
python3 -m unittest discover -s tests
python3 -m src.main
```

The demo should generate:

```text
output/email_log.csv
```

## Modal Setup

The repo includes `modal_app.py` so users can deploy the email manager to Modal.

Modal rules:

- Deploy the dry-run endpoint first.
- Use Modal secrets for environment variables.
- Never put real tokens in code.
- Keep `ENABLE_EMAIL_SEND=false` until the user explicitly enables sending.
- The `dry_run` endpoint should only prove deploy/auth and must not touch Gmail, Sheets, Telegram, or LLM APIs.
- Public Modal endpoints must require `Authorization: Bearer <API_AUTH_TOKEN>`.

The Modal app should prove:

- deploy works
- bearer auth works
- dry-run auth works
- no real email is sent
- no external services are required for the first deployment

## Staged Real Setup

Follow `docs/END_TO_END_SETUP.md` (roadmap table at the top, then staged sections).

Order:

1. Local sample-email demo
2. Modal dry-run deploy
3. Dedicated collaboration inbox
4. Gmail read-only test
5. Notification test
6. Optional model setup for draft generation
7. Sending disabled dry run
8. Sending enabled only after explicit confirmation in configuration

## Test Plan

Tests must cover:

- spam is ignored
- pricing requests are flagged
- clear daytime collab goes to review
- clear off-hours collab can auto-reply
- stale follow-up thread gets a follow-up action
- unclear collab is flagged

## Real Sending Gate

Add real sending only after local logic, model setup, Gmail read-only, Sheets logging, Telegram review, and sending-disabled dry run are correct.
