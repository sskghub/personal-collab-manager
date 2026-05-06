# Contributing

Thanks for improving Personal Collab Manager.

## Before opening a PR

- Run `python3 -m unittest discover -s tests`
- Run `python3 -m src.main` and confirm `output/email_log.csv` updates
- Keep sample data synthetic; do not commit credentials, real inbox content, or live URLs
- Respect the default: no real email sending unless `ENABLE_EMAIL_SEND` is explicitly enabled in the operator environment

## Documentation

Integration order lives in [docs/END_TO_END_SETUP.md](docs/END_TO_END_SETUP.md). Prefer small, focused changes to docs and code together when behavior changes.

## Security

See [docs/SECURITY_CHECKLIST.md](docs/SECURITY_CHECKLIST.md).
