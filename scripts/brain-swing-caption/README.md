# Local verification for the Linux scanner

Use a local scanner source copy matching Linux release `9f0255a` and its
Python dependencies. SCANNER is the directory containing pin_bars.py.
STAGED must be a new path outside the source tree. The shared staging tool
accepts a Brain path but this manifest only touches the scanner.

```sh
python3 scripts/brain-first/stage.py --package scripts/brain-swing-caption \
  --scanner "$SCANNER" --brain "$SCANNER" --output "$STAGED"
PYTHONPATH="$STAGED/scanner:$SCANNER" python3 -B scripts/brain-swing-caption/verify_caption.py -v
```

The fixture mocks database calls, Telegram HTTP and the late edit API.
Use the canonical [Telegram alert reference](../../TELEGRAM_ALERT_LOGIC.md)
for behavior. Before an approved release verify the original file hash,
retain a rollback copy and install only the staged scanner file with its
existing owner and permissions. Check the resulting hash and worker health
after the approved restart. Observe a natural alert without replaying a queue.
