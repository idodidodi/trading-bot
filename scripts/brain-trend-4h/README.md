# Four-hour trend scoring package

This incremental package uses the scanner and Brain sources from Linux release `0aec75e`. The canonical behavior is in [TELEGRAM_ALERT_LOGIC.md](../../TELEGRAM_ALERT_LOGIC.md). The older standalone checkout is a different application.

## Local verification

Use local source copies. `SCANNER` contains the matching `signal_contract.py` and `trend_pin_bars.py`. `BRAIN` points to the installed Python package directory. `STAGED` is a new directory. Staging checks the original and resulting SHA-256 hashes, compiles Python and never installs files. The new file must be absent from the inputs.

```sh
python3 scripts/brain-first/stage.py --package scripts/brain-trend-4h \
    --scanner "$SCANNER" --brain "$BRAIN" --output "$STAGED"
PYTHONPATH="$STAGED:$STAGED/scanner:$SCANNER" python3 scripts/brain-trend-4h/verify_votes.py -v
```

Tests require psycopg 3 and PostgreSQL tools on PATH. They use a private temporary Unix socket cluster with synthetic candles, no network listener and no messaging. Also run the [original regression checks](../brain-first/README.md) with the four staged files overlaid. Validate source drift before release, keep a rollback copy, install the four matched files together and verify hashes and the existing services. No SQL, Companion change or dashboard deployment is included. Do not rerun the earlier release migration.
