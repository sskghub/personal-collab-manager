from __future__ import annotations

import csv
from pathlib import Path


FIELDS = ["email_id", "sender", "subject", "category", "action", "reason", "draft_reply"]


def write_email_log(rows: list[dict], output_path: str = "output/email_log.csv") -> Path:
    path = Path(output_path)
    path.parent.mkdir(parents=True, exist_ok=True)

    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in FIELDS})

    return path
