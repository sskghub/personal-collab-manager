# End-To-End Setup

This guide moves from a fresh clone to a production-style collaboration inbox workflow. The repository defaults to **no real email sending**.

## Setup roadmap

Overview of all stages (details in the sections below):

| Stage | Name | Goal |
| ----- | ---- | ---- |
| 0 | Clone | Get the repository locally |
| 1 | Local demo | Run tests and sample-email classification |
| 2 | Modal dry run | Deploy auth-only endpoints; no Gmail or sends |
| 3 | Collaboration inbox | Choose or create a dedicated inbox for collab mail |
| 4 | Gmail read-only | Read and log messages; still no replies |
| 5 | Notifications | Telegram review alerts and button callbacks |
| 6 | LLM drafting (optional) | Customize prompts; drafts stay behind review rules |
| 7 | Sending-disabled dry run | Full stack with `ENABLE_EMAIL_SEND=false` |
| 8 | Real sending | Enable only after stage 7 checks pass |

**Related:** `README.md` (quick start), `docs/MODAL_SETUP.md`, `docs/GMAIL_PUSH_SETUP.md`, `docs/SETUP_CHECKLIST.md`, `docs/SECURITY_CHECKLIST.md`.

---

## Stage 0 — Clone

Clone into a new folder:

```bash
git clone https://github.com/sskghub/personal-collab-manager
cd personal-collab-manager
```

Or clone into the current directory:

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

- use a dedicated collab address instead of a mixed personal inbox
- keep only collaboration or sponsor-related mail in scope for testing
- send test messages from a second account
- avoid first tests on live brand or sponsor threads

Done when:

- the monitored inbox is chosen
- test mail can be sent into it from another account
- label or filter strategy is decided

## Stage 4 — Gmail Read-Only

Add Gmail with sending disabled first.

Before running Gmail, create the Google Sheet dashboard where the app logs decisions.

Create a Sheet with a tab named `mail_db`, then add this header row:

```text
email_id,from,subject,body_preview,category,sub_category,action,draft_reply,quoted_price,status,received_at,sent_at,thread_id,message_id_header,follow_up_count,last_follow_up_at,icp_score,icp_reason
```

Copy the Sheet ID from the URL and set it as `SHEET_ID`. Keep `SHEET_TAB=mail_db` unless the tab was renamed.

The app uses the same Google OAuth credentials for Gmail and Sheets. The Google account used for OAuth must have edit access to the Sheet. The simplest path is to create the Sheet from that same account. If the Sheet is owned elsewhere, share it with the OAuth account as an editor.

The first Gmail integration should:

- list recent messages
- parse sender, subject, body, thread ID
- write to the Sheet or log
- apply labels only after label names are confirmed
- send no replies

Done when:

- the Sheet exists with the required header row
- the OAuth account can edit the Sheet
- `SHEET_ID` and `SHEET_TAB` are configured
- the app can read the test collab inbox
- test messages appear in the Sheet or log
- no email is sent

## Stage 5 — Notifications

Add Telegram review notifications.

The app supports Telegram alerts and inline buttons for Send, Edit, and Ignore.

Done when:

- a test review alert is delivered
- the alert includes sender, subject, email preview, draft reply, action, and reason
- no bot token is printed in logs
- button callbacks update the Sheet as expected

### Sending disabled (`ENABLE_EMAIL_SEND=false`)

With sending disabled, **Send Reply** and related actions must not deliver mail. Telegram should show a blocked state (for example a message that references `ENABLE_EMAIL_SEND=false`). That behavior is expected for stage 7; it confirms the guardrail before stage 8.

## Stage 6 — Optional LLM Drafting

Enable LLM drafting only after Gmail, Sheets, and Telegram work.

Before enabling LLM replies, customize prompt rules for the deployment. Do not ship generic template wording unchanged.

Customize:

- creator or business name
- niche and accepted collaboration types
- categories and escalation rules
- reply tone and signature
- pricing behavior
- topics that must always go to review

The LLM should draft:

- collaboration replies
- follow-up nudges
- short review notes

The LLM should not operate without guardrails. Keep rules for:

- pricing or media kit requests
- risky messages
- unclear asks
- sending disabled until approved

To allow quoted prices, configure a private `PRICING_TABLE` in `.env` or Modal secrets. Do not commit real rates to the repo. If pricing is not configured, route pricing and media kit requests to human review.

Done when:

- the model key is loaded from environment variables
- prompt rules match the deployment
- a test draft is generated
- risky messages still go to review

## Stage 7 — Sending Disabled Dry Run

Before enabling real sending, run the deployed app with `ENABLE_EMAIL_SEND=false`.

Done when:

- intended actions are visible in logs or UI ("would send" behavior)
- the log records the intended action
- notifications still work
- `ENABLE_EMAIL_SEND=false`
- Telegram send or edit paths do not deliver mail while the flag is false

## Stage 8 — Real Sending

Enable real sending only after all previous stages succeed.

Rules:

- start with controlled test messages
- keep sending disabled for risky categories
- keep pricing or media kit requests in review
- log every sent message
- retain a manual kill switch (`ENABLE_EMAIL_SEND`)

Done when:

- one safe off-hours test message is processed end-to-end
- one daytime message goes to review as designed
- one pricing message is flagged
- one stale-thread follow-up is handled as designed
- sending can be disabled immediately via configuration
