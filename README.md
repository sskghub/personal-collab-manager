# Personal Collab Manager

Sample-first collaboration inbox assistant: classify mail, route daytime vs off-hours behavior, draft replies, and optionally connect Gmail, Google Sheets, Telegram, Modal, and an LLM. **Outbound email is disabled by default** (`ENABLE_EMAIL_SEND=false`).

## Documentation

| Doc | Purpose |
| --- | ------- |
| [docs/END_TO_END_SETUP.md](docs/END_TO_END_SETUP.md) | **Full setup roadmap** (stages 0–8) |
| [docs/MODAL_SETUP.md](docs/MODAL_SETUP.md) | Modal deploy and dry-run checks |
| [docs/GMAIL_PUSH_SETUP.md](docs/GMAIL_PUSH_SETUP.md) | Optional Gmail Pub/Sub push |
| [docs/SETUP_CHECKLIST.md](docs/SETUP_CHECKLIST.md) | Checklist per stage |
| [docs/SECURITY_CHECKLIST.md](docs/SECURITY_CHECKLIST.md) | Secrets and safety |
| [docs/CLAUDE_CODE_PROMPTS.md](docs/CLAUDE_CODE_PROMPTS.md) | Optional prompts for AI coding tools |
| [CLAUDE.md](CLAUDE.md) | Architecture and agent-oriented notes |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Tests and PR expectations |

## Prerequisites

- Git
- Python 3.11+
- Optional: [Modal](https://modal.com/) account for hosted deployment

## Features

- Reads `sample_emails.json`, classifies and decides actions, writes `output/email_log.csv`
- Unit tests for routing rules (no network calls in tests)
- `modal_app.py` for scheduled processing, Sheets logging, Telegram review, optional LLM (when configured), and **draft-only** follow-up nudges (up to 3 + breakup; gaps and ICP columns on the sheet; cron every 12h)

## Quick start

New folder:

```bash
git clone https://github.com/sskghub/personal-collab-manager
cd personal-collab-manager
python3 -m unittest discover -s tests
python3 -m src.main
```

Current directory (e.g. empty editor workspace):

```bash
git clone https://github.com/sskghub/personal-collab-manager.git .
python3 -m unittest discover -s tests
python3 -m src.main
```

Open `output/email_log.csv`. The CLI prints a short setup roadmap and points to `docs/END_TO_END_SETUP.md` for integrations.

## Local completion criteria

- `python3 -m src.main` creates `output/email_log.csv`
- Each sample row has `category`, `action`, `reason`, and `draft_reply`
- Daytime collab → `send_to_review`; safe off-hours collab → `auto_reply`; pricing/risk → `flag_for_review`; stale thread → `send_follow_up`; spam/irrelevant → `ignore`
- `python3 -m unittest discover -s tests` passes

## Integration completion criteria

- Dedicated collaboration inbox chosen
- Gmail read-only path verified
- Notification path verified
- Logs write correctly
- Sending remains off until `ENABLE_EMAIL_SEND=true` is set deliberately
- At least one test message processed without exposing secrets

## Configuration

Copy `.env.example` to `.env` for local experimentation. Use Modal secrets or a secure secret store in production. Never commit credentials.

## Safety

- No real inbox data, API keys, OAuth tokens, or Sheet IDs ship in this repository
- Local tests do not call external APIs
- Real sending requires explicit `ENABLE_EMAIL_SEND=true`

## Optional: AI-assisted setup

Coding assistants (Claude Code, Cursor, Codex, etc.) can follow `CLAUDE.md` and `docs/END_TO_END_SETUP.md`. Copy prompts from `docs/CLAUDE_CODE_PROMPTS.md` if needed. Restrict tools to the project directory; do not paste live secrets into chat.

Example constraints for an assistant:

```text
Work only in this repository folder.
Read CLAUDE.md, run tests, run python3 -m src.main, summarize output/email_log.csv.
Follow docs/END_TO_END_SETUP.md for integration order.
Do not enable ENABLE_EMAIL_SEND or connect live Gmail until the staged checklist is complete.
```

## License

See [LICENSE](LICENSE).
