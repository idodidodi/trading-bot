# Readable IDs release package

Incremental Linux source package on eeea98b. Use the installed source copies
matching manifest.json, including scanner dependencies and alert-symbol-map.xml.
See the [canonical alert reference](../../TELEGRAM_ALERT_LOGIC.md).
Run from the release repository with an unused STAGED path, a Python
environment with scanner dependencies, and PostgreSQL tools on PATH.

```sh
python3 scripts/brain-first/stage.py --package scripts/signal-aliases \
  --scanner "$SCANNER" --brain "$BRAIN" --output "$STAGED"
export PYTHONPATH="$STAGED/scanner:$SCANNER:$STAGED/brain"
python3 -B scripts/signal-aliases/verify.py
python3 -B scripts/brain-swing-caption/verify_caption.py -v
```

The fixture uses an isolated local PostgreSQL cluster with TCP disabled.
Its fake HTTP transport, ledger and settings require no service credentials.
The optional history aliases map is keyed by existing source IDs. Track
tuples append the parent event after reason. Consumers without that field
continue to work. The history reader still applies the original authorization
and approval filters before selecting aliases.

## Approved rollout only

1. Recheck the scanner and history hashes, backups, schema owner, role
   membership, default ACLs, available names and sequence permissions.
   Abort on drift or unplanned grants. Run migration.sql once as the
   bot_runtime owner in trading_runtime with psql -X -v ON_ERROR_STOP=1.
   Verify trading_worker can only insert/read mappings and read the view.
   The history reader runs as owner. No grants to public API or execution roles.
2. Stage only the manifest outputs with existing ownership and modes.
   Pair the history reader with the separately pinned Companion log patch.
   Replace files during a controlled cutover of the sole existing scanner
   and Companion services. Do not restart the scorer, executor or API.
   Verify hashes, service health, a completed scan and natural receipts.
   Compare an authorized log row, Telegram display and child lineage where
   available. Check both frontends only after their separate approvals.
3. Roll back by restoring the saved writers and history reader. Keep the
   mapping tables, sequence, and backward-compatible presentation readers
   for existing cards, including overflow metadata. Never reset the sequence.
   If a renderer must roll back, first verify there are no outstanding cards
   requiring its new snapshot fields. Revert the UI independently. Do not
   rewrite receipts or trigger redelivery.
