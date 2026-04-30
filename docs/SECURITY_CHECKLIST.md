# Security Checklist

Before sharing, deploying, or recording:

- [ ] No `.env` file is committed.
- [ ] No API keys are committed.
- [ ] No OAuth refresh tokens are committed.
- [ ] No real Gmail messages are committed.
- [ ] No real sponsor or lead names are committed.
- [ ] No private rate card or real pricing numbers are committed.
- [ ] No Sheet IDs are committed.
- [ ] No private Modal endpoint URLs are committed.
- [ ] `ENABLE_EMAIL_SEND=false` by default.
- [ ] Modal endpoints require bearer auth when they do real work.
- [ ] Dry-run endpoints do not call Gmail, notifications, Sheets, or LLM APIs.
- [ ] `modal_app.py` reads all private config from env vars or Modal secrets.
- [ ] Public prompts use generic creator/team placeholders, not private creator identity.
- [ ] LLM prompt rules are customized privately before live use.
- [ ] Google Sheet dashboard access is verified before approval buttons or sending are enabled.
- [ ] The shared Modal secret name is generic.
- [ ] Pricing/media kit requests are flagged for review.
- [ ] Risky categories are flagged for review.
- [ ] Sending is enabled only after explicit user approval.

Suggested scan:

```bash
rg -i "sk-|bearer |refresh_token|client_secret|bot_token|sheet_id|modal.run|gmail.com|api_key|password|secret|token|/Users/"
```

Expected result:

- placeholder names in `.env.example` are okay
- real values are not okay
