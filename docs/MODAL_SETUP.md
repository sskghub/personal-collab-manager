# Modal Setup

This repo includes a Modal app in `modal_app.py`.

It includes scheduled Gmail processing, Telegram review buttons, Google Sheets logging, **draft-only** multi-stage follow-up nudges (cron every 12h), stale draft reminders, inbox audit, and optional Gmail Pub/Sub push.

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

Expected (shape may include an informational `message` field):

```json
{
  "status": "dry_run_ok",
  "email_sending_enabled": false,
  "message": "Modal deploy and bearer auth work. No Gmail or email sending was triggered."
}
```

## What The Dry Run Does Not Do

- does not read Gmail
- does not send email
- does not call an LLM
- does not send Telegram or Slack alerts
- does not write Google Sheets

Those integrations exist in `modal_app.py`, but they require your own env vars and should be connected only after the dry-run deployment works.

## Google Sheet Dashboard

Create a Google Sheet before connecting Gmail or Telegram review buttons.

1. Create a Sheet.
2. Add a tab named `mail_db`, unless you plan to use a different `SHEET_TAB`.
3. Add this header row:

```text
email_id,from,subject,body_preview,category,sub_category,action,draft_reply,quoted_price,status,received_at,sent_at,thread_id,message_id_header,follow_up_count,last_follow_up_at,icp_score,icp_reason
```

4. Copy the Sheet ID from the URL and set it as `SHEET_ID`.
5. Make sure the Google account connected through OAuth has edit access to the Sheet. The simplest setup is to create the Sheet from that same account. If another account owns it, share the Sheet with the connected Google account as an editor.

## Full Secret Shape

To connect integrations later, update the same Modal secret with:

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
