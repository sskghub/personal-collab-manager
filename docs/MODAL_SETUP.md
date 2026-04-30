# Modal Setup

This repo includes a Modal app in `modal_app.py`.

It includes scheduled Gmail processing, Telegram review buttons, Google Sheets logging, follow-up nudges, stale draft reminders, inbox audit, and optional Gmail Pub/Sub push.

The `dry_run` endpoint only proves deployment and auth. It does not process Gmail or send emails.

## Install Modal

```bash
python3 -m pip install modal
modal setup
```

## Create Secret

Use a random token for local testing.

```bash
modal secret create personal-collab-manager-env \
  API_AUTH_TOKEN="replace-with-a-random-local-token" \
  ENABLE_EMAIL_SEND="false" \
  MODAL_APP_NAME="personal-collab-manager" \
  CREATOR_NAME="Your Brand" \
  CREATOR_NICHE="your niche" \
  TEAM_SIGNATURE="Your Team"
```

Do not commit the token.

## Deploy

```bash
modal deploy modal_app.py
```

## Test Health

Open the Modal dashboard and copy your endpoint URL.

The health endpoint is safe:

```bash
curl https://YOUR-MODAL-HEALTH-URL
```

Expected:

```json
{"status":"ok","app":"personal-collab-manager","email_sending_enabled":false}
```

## Test Auth

Call `dry_run` without auth first.

Expected: `401`.

Then call it with your bearer token.

```bash
curl -X POST https://YOUR-MODAL-DRY-RUN-URL \
  -H "Authorization: Bearer $API_AUTH_TOKEN"
```

Expected:

```json
{
  "status": "dry_run_ok",
  "processed": 7
}
```

## What The Dry Run Does Not Do

- does not read Gmail
- does not send email
- does not call an LLM
- does not send Telegram or Slack alerts
- does not write Google Sheets

Those integrations exist in `modal_app.py`, but they require your own env vars and should be connected only after the dry-run deployment works.

## Full Secret Shape

When you are ready to connect the integrations, update the same Modal secret with:

```bash
modal secret create personal-collab-manager-env \
  API_AUTH_TOKEN="replace-with-a-random-token" \
  ENABLE_EMAIL_SEND="false" \
  CREATOR_NAME="Your Brand" \
  CREATOR_NICHE="your niche" \
  TEAM_SIGNATURE="Your Team" \
  GMAIL_CLIENT_ID="..." \
  GMAIL_CLIENT_SECRET="..." \
  GMAIL_REFRESH_TOKEN="..." \
  SHEET_ID="..." \
  SHEET_TAB="mail_db" \
  TELEGRAM_BOT_TOKEN="..." \
  TELEGRAM_CHAT_ID="..." \
  LLM_API_KEY="..." \
  PRICING_TABLE="your private rate card, optional" \
  TAVILY_API_KEY="..."
```

Keep `ENABLE_EMAIL_SEND=false` until Gmail reading, Sheets logging, Telegram review, and draft quality are all verified.
