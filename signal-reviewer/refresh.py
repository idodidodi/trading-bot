"""Produce a private, atomic cache for the authenticated reviewer."""
import json
import os
from pathlib import Path
import tempfile

import psycopg
from snapshot import snapshot


def refresh():
    bot_id = os.environ["REVIEW_BOT_ID"]
    if not bot_id.isdecimal():
        raise ValueError("Expected numeric bot ID")
    with psycopg.connect("dbname=trading_runtime host=/var/run/postgresql",
                         options="-c default_transaction_read_only=on", connect_timeout=5) as db:
        data = snapshot(db, bot_id, 7)
        installation, = db.execute(
            "SELECT installation FROM bot_runtime.runtime_control WHERE id=1 AND enabled"
        ).fetchone()
    cache = Path(os.environ["XDG_RUNTIME_DIR"]) / "signal-reviewer"
    cache.mkdir(mode=0o700, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=cache, delete=False) as output:
        try:
            json.dump(data, output, allow_nan=False, separators=(",", ":"))
            output.close()
            os.replace(output.name, cache / f"{installation}.json")
        finally:
            Path(output.name).unlink(missing_ok=True)


if __name__ == "__main__":
    refresh()
