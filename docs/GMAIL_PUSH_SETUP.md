# Gmail Push Setup

Gmail Pub/Sub push makes Gmail call your Modal endpoint when a new email arrives. The 15-minute cron stays as a fallback.

Do this only after the normal cron path is working with `ENABLE_EMAIL_SEND=false`.

## What The Code Already Has

- `cron_renew_gmail_watch` renews Gmail `users.watch()` daily.
- `gmail_push_webhook` receives Pub/Sub push events and triggers `_process_emails_logic`.
- Dedup through the Sheet prevents double-handling when cron and push both run.
- The push webhook is only registered when `GCP_PROJECT_ID` is set.

## One-Time GCP Setup

Create or pick the GCP project that owns your Gmail OAuth client.

```bash
gcloud services enable pubsub.googleapis.com --project=<PROJECT_ID>
gcloud pubsub topics create gmail-push-collab --project=<PROJECT_ID>
```

Grant Gmail permission to publish:

```bash
gcloud pubsub topics add-iam-policy-binding gmail-push-collab \
  --project=<PROJECT_ID> \
  --member="serviceAccount:gmail-api-push@system.gserviceaccount.com" \
  --role="roles/pubsub.publisher"
```

Create the push subscription after Modal shows your `gmail_push_webhook` URL:

```bash
gcloud pubsub subscriptions create gmail-push-collab-sub \
  --project=<PROJECT_ID> \
  --topic=gmail-push-collab \
  --push-endpoint="https://YOUR-MODAL-GMAIL-PUSH-WEBHOOK-URL?token=<API_AUTH_TOKEN>" \
  --ack-deadline=60 \
  --message-retention-duration=10m
```

## Enable In Modal

Update your Modal secret:

```bash
modal secret create personal-collab-manager-env \
  GCP_PROJECT_ID="<PROJECT_ID>" \
  PUBSUB_TOPIC_NAME="gmail-push-collab" \
  GMAIL_WATCH_LABEL_IDS="INBOX" \
  ENABLE_EMAIL_SEND="false"
```

Keep all existing secret values when updating. Redeploy:

```bash
modal deploy modal_app.py
```

Seed the first watch:

```bash
modal run modal_app.py::cron_renew_gmail_watch
```

Done when a test email creates a Modal log entry for `gmail_push_webhook` and the same message is not duplicated by the cron.
