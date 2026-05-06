# Optional Prompts For AI Coding Tools

Copy or adapt these when using Claude Code, Cursor, Codex, or similar. They assume the repo is already cloned.

## Prompt 0 — Clone Into The Current Folder

Use when an empty folder should receive the repository contents.

```text
Clone and set up this repo in the current open folder:
https://github.com/sskghub/personal-collab-manager

Run pwd and ls first.

If the current folder is empty:
git clone https://github.com/sskghub/personal-collab-manager.git .

If the folder is not empty and does not contain this repository, stop and report the conflict.
Do not use another clone path on the machine unless the operator directs otherwise.

After cloning: read CLAUDE.md, run tests, run the sample-email demo, summarize output/email_log.csv.

Keep ENABLE_EMAIL_SEND=false.
Do not connect Gmail.
Do not use production API keys.
Do not deploy to Modal yet.
Do not send email.
```

## Prompt 1 — Understand The Repository

```text
Read CLAUDE.md and README.md.

Summarize what Personal Collab Manager does.
List the setup stages from local demo through Modal dry-run and Gmail integration.

Do not edit files yet.
```

## Prompt 2 — Run Local Demo

```text
Run local setup:

1. Run the tests.
2. Run the sample-email demo.
3. Open or summarize output/email_log.csv.
4. State whether the local setup checklist in README is satisfied.

Do not connect Gmail.
Do not use API keys.
Do not send email.
```

## Prompt 3 — Prepare Modal Dry Run

```text
Read docs/MODAL_SETUP.md.

Verify the repo supports a safe Modal dry-run deploy.
Confirm the dry_run endpoint does not call Gmail, notifications, Sheets, or any LLM.
Confirm modal_app.py reads secrets from the environment and ENABLE_EMAIL_SEND defaults to false.
Output the exact Modal CLI commands to run.

Do not deploy until approved.
```

## Prompt 4 — After Modal Deploy

```text
Modal deploy is complete.

Verify:
1. GET health returns ok
2. POST dry_run returns 401 without Authorization
3. POST dry_run succeeds with Bearer token
4. ENABLE_EMAIL_SEND is false in responses

Do not add Gmail yet.
```

## Prompt 5 — Gmail Read-Only Plan

```text
Wire Gmail with sending disabled.

Goals:
- create or verify the Google Sheet dashboard
- confirm mail_db headers
- confirm the OAuth account can edit the Sheet
- read test mail from the dedicated collaboration inbox
- parse sender, subject, body, thread ID
- write to the Sheet or log
- send no replies

Output: missing env vars or secrets, Sheet requirements, label notes, and one safe inbox test procedure.
Keep ENABLE_EMAIL_SEND=false.
```

## Prompt 6 — Customize LLM Rules

```text
Before enabling LLM replies, customize prompt rules for the deployment.

Inspect modal_app.py and list what to change for:
- creator or business name
- niche
- collaboration categories
- escalation rules
- reply tone
- team signature
- pricing behavior

Rules:
- do not add real pricing numbers to the repository
- use PRICING_TABLE from private env or Modal secrets if quoting prices
- without pricing config, route pricing and media kit requests to review
- test with synthetic emails only

Do not enable email sending.
```

## Prompt 7 — Notification Setup Plan

```text
Verify Telegram review notifications.

Goals:
- test alert for messages that need review
- include sender, subject, preview, draft reply, action, reason
- Send / Edit / Ignore callbacks update the Sheet safely
- no tokens in code or logs
- no email sends

Output a safe implementation plan first.
```

## Prompt 8 — Sending Gate Audit

```text
Before enabling real sending, audit the repository.

Confirm:
- ENABLE_EMAIL_SEND is still false
- risky messages are flagged
- pricing and media kit requests are flagged
- daytime messages go to review
- only safe off-hours paths can auto-reply under rules
- sent mail is logged
- kill switch exists

Do not enable sending unless explicitly approved.
```
