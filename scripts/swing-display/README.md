# Linux scanner caption package

Base fda94f4, with the readable-ID and ATR repairs installed.
See [Telegram alert logic](../../TELEGRAM_ALERT_LOGIC.md) for the behavior.
Use a local copy of the installed scanner and its dependencies. OUT must be new.

```sh
(cd "$SCANNER" && shasum -a 256 -c "$DEPENDENCIES")
python3 scripts/brain-first/stage.py --package scripts/swing-display \
  --scanner "$SCANNER" --brain "$SCANNER" --output "$OUT"
export PYTHONPATH="$OUT/scanner:$SCANNER"
python3 -B scripts/swing-display/verify.py -v
python3 -B scripts/brain-swing-caption/verify_caption.py -v
python3 -B scripts/report-coverage/test_watch.py
```

DEPENDENCIES is the absolute path of dependencies.sha256 in this directory.
SAVED_NEAR optionally points to the private Dec 29 09:00 Israel trend pin
payload in place of the minimal fixture. Keep receipts and payloads outside Git.
No network transport in tests. The displayed score uses a mock decision.

After approval recheck hashes, save the original three files and install
only the staged scanner files preserving permissions. Restart the existing
trading-bot-postgres.service once. Verify hashes, completed scans and the
next eligible natural alert. Roll back by restoring the three saved files
and reloading the scanner with approval. No database or dashboard changes.
