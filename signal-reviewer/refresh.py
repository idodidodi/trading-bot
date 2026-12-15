"""Produce a private, atomic cache for the authenticated reviewer."""
import base64
import gzip
import json
import os
from pathlib import Path
import tempfile

import psycopg
from snapshot import snapshot
from minute_windows import windows
from public_prices import read_cache


def merge_history(public, history):
    for feed, entries in history.items():
        extra = {row[0]: row for item in entries.values() for row in item["rows"]}
        if extra:
            frames = public.setdefault(feed, {})
            extra.update((row[0], row) for row in frames.get("1m", []))
            frames["1m"] = sorted(extra.values())


def refresh():
    bot_id = os.environ["REVIEW_BOT_ID"]
    if not bot_id.isdecimal():
        raise ValueError("Expected numeric bot ID")
    cache = Path(os.environ["XDG_RUNTIME_DIR"]) / "signal-reviewer"
    public = read_cache(cache / "prices.json")
    merge_history(public, read_cache(cache / "minutes.json"))
    names = {}
    with psycopg.connect("dbname=trading_runtime host=/var/run/postgresql",
                         options="-c default_transaction_read_only=on", connect_timeout=5) as db:
        data = snapshot(db, bot_id, 7, public, names)
        installation, = db.execute(
            "SELECT installation FROM bot_runtime.runtime_control WHERE id=1 AND enabled"
        ).fetchone()
    cache.mkdir(mode=0o700, exist_ok=True)
    requests = {names[key]: sorted(spans) for key, spans in windows(data).items()}
    tmp = cache / "windows.tmp"
    tmp.write_text(json.dumps(requests))
    os.replace(tmp, cache / "windows.json")
    # The dashboard gateway transports JSON. Compress only the optional detail
    # so older clients can still read the original snapshot without API changes.
    raw = json.dumps(data.pop("lower"), allow_nan=False, separators=(",", ":")).encode()
    data["lowerGzip"] = base64.b64encode(gzip.compress(raw, compresslevel=3)).decode("ascii")
    with tempfile.NamedTemporaryFile("w", dir=cache, delete=False) as output:
        try:
            json.dump(data, output, allow_nan=False, separators=(",", ":"))
            output.close()
            os.replace(output.name, cache / f"{installation}.json")
        finally:
            Path(output.name).unlink(missing_ok=True)


if __name__ == "__main__":
    refresh()
