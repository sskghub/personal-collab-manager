# Personal Collab Manager

A personal collaboration email manager that can be set up with an AI coding agent.

It includes a local demo, Modal deployment, Gmail processing, Telegram review alerts, Google Sheets logging, LLM draft generation, and follow-up reminders. Email sending is disabled by default.

## Prerequisites

- Git
- Python 3.11+
- A terminal or an AI coding tool such as Claude Code, Cursor, or Codex
- Optional for deployment: a Modal account

## What It Does

- Reads sample emails from `sample_emails.json`
- Classifies each email
- Applies daytime vs off-hours behavior
- Detects stale follow-up opportunities
- Writes decisions to `output/email_log.csv`
- Runs local tests for the core rules
- Includes a deployable `modal_app.py`
- Supports Gmail, Google Sheets, Telegram, LLM drafting, company reputation lookup, review buttons, stale draft reminders, inbox audit, and follow-up nudges when configured
- Guides you through dedicated collaboration email setup
- Guides you through Gmail read-only, notifications, and final sending checks

## Setup Checklist

Local setup is done when:

- `python3 -m src.main` creates `output/email_log.csv`
- each sample email gets a `category`, `action`, `reason`, and `draft_reply`
- daytime collab emails route to `send_to_review`
- safe off-hours collab emails route to `auto_reply`
- pricing or risky emails route to `flag_for_review`
- stale threads route to `send_follow_up`
- spam or irrelevant emails route to `ignore`
- `python3 -m unittest discover -s tests` passes

End-to-end setup is done when:

- you have a dedicated collaboration inbox
- Gmail read-only access is tested
- notification alerts are tested
- logs are writing correctly
- sending is still disabled until you explicitly enable it
- one test email can be processed without exposing secrets

## Quick Start

Clone into a new folder:

```bash
git clone https://github.com/sskghub/personal-collab-manager
cd personal-collab-manager
python3 -m unittest discover -s tests
python3 -m src.main
```

Or, if you already opened an empty folder and want the project files to appear in that folder:

```bash
git clone https://github.com/sskghub/personal-collab-manager.git .
python3 -m unittest discover -s tests
python3 -m src.main
```

Then open:

```text
output/email_log.csv
```

## Use With Claude Code, Cursor, Or Codex

Open this repo in your agentic coding tool and paste:

```text
Use the current open folder only.
First run pwd and ls so you know where you are.

If this folder is empty, clone the repo into this exact folder:
git clone https://github.com/sskghub/personal-collab-manager.git .

If this folder is not empty and does not already contain this repo, stop and ask me what to do.
Do not use any existing clone elsewhere on my machine.
Do not switch to a different folder.

Read CLAUDE.md first.
Set up this repo locally.
Run the tests.
Run the sample-email demo.
Show me the generated output/email_log.csv.
Then walk me through docs/END_TO_END_SETUP.md step by step.

Do not send real emails.
Do not use real API keys.
Do not connect external services until I explicitly say which step I am on.
```

## Setup Docs

- `docs/END_TO_END_SETUP.md` — full staged setup path
- `docs/MODAL_SETUP.md` — safe Modal dry-run deployment
- `docs/GMAIL_PUSH_SETUP.md` — optional Gmail Pub/Sub push setup
- `docs/CLAUDE_CODE_PROMPTS.md` — exact prompts to paste into Claude Code, Cursor, or Codex
- `docs/SETUP_CHECKLIST.md` — checks for each setup stage
- `docs/SECURITY_CHECKLIST.md` — what must never be committed or shown

## Safety

This repo is safe to clone because:

- no real emails are included
- no API keys are included
- no OAuth tokens are included
- no live endpoint URLs are included
- no Sheet IDs are included
- no private rate card is included
- local tests do not call external APIs
- real integrations require your own env vars and Modal secret
- real sending stays disabled until `ENABLE_EMAIL_SEND=true`

When you are ready to connect real services, do it in layers:

1. Local sample emails
2. Dedicated collaboration inbox
3. Google Sheet dashboard
4. Gmail read-only
5. Review notifications
6. LLM prompt customization
7. Draft replies
8. Daytime review flow
9. Off-hours safe auto-reply
10. Follow-up nudges

Sending real email should be the final step.
