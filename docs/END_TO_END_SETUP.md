# End-To-End Setup

This guide takes you from a fresh clone to a working email manager setup.

The default repo does **not** send real emails.

## Stage 0 — Clone

Clone into a new folder:

```bash
git clone https://github.com/sskghub/personal-collab-manager
cd personal-collab-manager
```

Or clone into the folder you already opened:

```bash
git clone https://github.com/sskghub/personal-collab-manager.git .
```

## Stage 1 — Local Demo

```bash
python3 -m unittest discover -s tests
python3 -m src.main
```

Done when:

- tests pass
- `output/email_log.csv` is created
- sample emails route to the expected actions

## Stage 2 — Modal Setup

Install and authenticate Modal:

```bash
python3 -m pip install modal
modal setup
```

Create a Modal secret for the dry-run endpoint:

```bash
modal secret create personal-collab-manager-env \
  API_AUTH_TOKEN="replace-with-a-random-local-token" \
  ENABLE_EMAIL_SEND="false"
```

Deploy:

```bash
modal deploy modal_app.py
```

Done when:

- Modal deploy succeeds
- `/health` returns `status: ok`
- `/dry_run` returns `401` without a bearer token
- `/dry_run` returns `dry_run_ok` with the bearer token
- no Gmail, notification, or LLM API is called

## Stage 3 — Dedicated Collaboration Email

Before connecting Gmail, create or choose one inbox for collaboration messages.

Recommended:

- use a dedicated collab email, not your personal inbox
- keep only collaboration/sponsor emails in scope
- send test emails from a second account
- never test first with real brand conversations

Done when:

- you know which inbox will be monitored
- you can send test emails into it from another account
- you know what labels or filters you want

## Stage 4 — Gmail Read-Only

Add Gmail only with sending disabled first.

Before running Gmail, create the Google Sheet dashboard where the app will log every decision.

Create a Sheet with a tab named `mail_db`, then add this header row:

```text
email_id,from,subject,body_preview,category,sub_category,action,draft_reply,quoted_price,status,received_at,sent_at,thread_id,message_id_header,follow_up_count,last_follow_up_at
```

Copy the Sheet ID from the URL and set it as `SHEET_ID`. Keep `SHEET_TAB=mail_db` unless you renamed the tab.

The app uses the same Google OAuth credentials for Gmail and Sheets. The Google account connected through OAuth must have edit access to the Sheet. The simplest setup is to create the Sheet from that same account. If you create it from a different account, share the Sheet with the connected Google account as an editor.

The first Gmail integration should:

- list recent messages
- parse sender, subject, body, thread ID
- write to your Sheet/log
- apply safe labels only after you confirm label names
- send no replies

Done when:

- the Sheet exists and has the required header row
- the connected Google account can edit the Sheet
- `SHEET_ID` and `SHEET_TAB` are configured
- the app can read your test collab inbox
- test messages appear in the Sheet/log
- no email is sent

## Stage 5 — Notifications

Add Telegram review notifications.

The app includes Telegram alerts and inline buttons for Send, Edit, and Ignore.

Done when:

- a test review alert is delivered
- the alert contains sender, subject, email preview, draft reply, action, and reason
- no private token is printed in logs
- button clicks update the Sheet correctly

## Stage 6 — Optional LLM Drafting

Enable LLM drafting only after Gmail, Sheets, and Telegram work.

Before enabling LLM replies, update the prompt rules for your own use case. Do not use the template wording blindly.

Customize:

- creator or business name
- niche and accepted collaboration types
- categories and escalation rules
- reply tone and signature
- pricing behavior
- risky topics that must always go to review

The LLM should draft:

- collaboration replies
- follow-up nudges
- short review notes

The LLM should not decide everything alone. Keep rules for:

- pricing/media kit requests
- risky messages
- unclear asks
- sending disabled until approved

If you want the assistant to quote prices, configure your own private `PRICING_TABLE` in `.env` or Modal secrets. Do not commit real rates to the repo. If you do not configure pricing, keep pricing/media kit requests in human review.

Done when:

- the model key is loaded from environment variables
- the LLM prompt rules match your actual use case
- a test draft is generated
- risky messages still go to review

## Stage 7 — Sending Disabled Dry Run

Before enabling real sending, run the real Modal app with `ENABLE_EMAIL_SEND=false`.

Done when:

- the system says what it would send
- the log records the intended action
- notifications still work
- `ENABLE_EMAIL_SEND=false`
- pressing Telegram send/edit does not send real mail while the flag is false

## Stage 8 — Real Sending

Enable real sending only after all previous stages work.

Rules:

- start with your own test emails
- keep sending disabled for risky categories
- keep pricing/media kit requests in review
- log every sent message
- keep a manual kill switch

Done when:

- one safe off-hours test email is processed correctly
- one daytime email goes to review
- one pricing email is flagged
- one stale thread follow-up is handled correctly
- you can disable sending immediately
