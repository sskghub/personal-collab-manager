# Claude Code Prompts

Use these prompts while setting up the repo.

## Prompt 0 — Clone Into The Current Folder

Use this when you have opened an empty folder and want the repo files to appear inside that exact folder.

```text
Clone and set up this repo in the current open folder:
https://github.com/sskghub/personal-collab-manager

First run pwd and ls so you know where you are.

If the current folder is empty, clone into this exact folder with:
git clone https://github.com/sskghub/personal-collab-manager.git .

If this folder is not empty and does not already contain this repo, stop and ask me what to do.
Do not use any existing clone elsewhere on my machine.
Do not switch to a different folder.
Do not create a nested folder unless I explicitly ask.

After cloning, read CLAUDE.md first, run the tests, run the sample-email demo, and summarize output/email_log.csv.

Keep ENABLE_EMAIL_SEND=false.
Do not connect Gmail.
Do not use real API keys.
Do not deploy to Modal yet.
Do not send emails.
```

## Prompt 1 — Understand The Repo

```text
Read CLAUDE.md and README.md first.

Explain what this Personal Collab Manager does.
Then tell me the setup stages from local demo to Modal dry-run to Gmail integration.

Do not edit files yet.
```

## Prompt 2 — Run Local Demo

```text
Run the local setup.

1. Run the tests.
2. Run the sample-email demo.
3. Open or summarize output/email_log.csv.
4. Confirm whether the local setup checklist is complete.

Do not connect Gmail.
Do not use any API keys.
Do not send emails.
```

## Prompt 3 — Prepare Modal Dry Run

```text
Read docs/MODAL_SETUP.md.

Check whether this repo has everything needed for a safe Modal dry-run deploy.
Verify the dry_run endpoint does not call Gmail, notifications, Sheets, or any LLM.
Also confirm the integration routes in modal_app.py require env vars/secrets and that ENABLE_EMAIL_SEND defaults to false.
Then give me the exact Modal setup commands I need to run.

Do not deploy until I confirm.
```

## Prompt 4 — After Modal Deploy

```text
I deployed the Modal app.

Help me verify:
1. health endpoint works
2. dry_run endpoint returns 401 without auth
3. dry_run endpoint returns dry_run_ok with bearer auth
4. ENABLE_EMAIL_SEND is false

Do not add Gmail yet.
```

## Prompt 5 — Gmail Read-Only Plan

```text
Now help me wire Gmail with sending disabled.

Goal:
- create or verify the Google Sheet dashboard
- confirm the Sheet has the required mail_db headers
- confirm the connected Google account has edit access to the Sheet
- read test emails from my dedicated collaboration inbox
- parse sender, subject, body, and thread ID
- write to the configured Sheet/log
- send no replies

Tell me which env vars/secrets are missing, what Sheet setup is required, what labels I need, and how to test one inbox run safely.
Keep ENABLE_EMAIL_SEND=false.
```

## Prompt 6 — Customize LLM Rules

```text
Before enabling LLM replies, help me customize the prompt rules for my use case.

Review modal_app.py and tell me what I need to update for:
- creator/business name
- niche
- collaboration categories
- escalation rules
- reply tone
- team signature
- pricing behavior

Important:
- do not add real pricing numbers to the repo
- use PRICING_TABLE from private env/Modal secrets if pricing replies are needed
- if pricing is not configured, pricing/media kit requests must go to human review
- test only with fake emails

Do not enable email sending.
```

## Prompt 7 — Notification Setup Plan

```text
Now help me verify Telegram review notifications.

Goal:
- send a test alert for messages that need review
- include sender, subject, email preview, draft reply, action, and reason
- confirm Send/Edit/Ignore buttons update the Sheet safely
- do not expose tokens in code or logs
- do not send emails

Give me the safe implementation plan first.
```

## Prompt 8 — Sending Gate

```text
Before enabling real email sending, audit the repo.

Confirm:
- ENABLE_EMAIL_SEND is still false
- risky messages are flagged
- pricing/media kit requests are flagged
- daytime messages go to review
- only safe off-hours messages can send
- every sent email will be logged
- there is a kill switch

Do not enable sending unless I explicitly approve.
```
