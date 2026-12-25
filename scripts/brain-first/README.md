# Linux Brain delivery candidate

This package targets the installed scanner, numeric Brain and Linux Companion sources. The checkout's standalone application is separate. No Cloudflare release is needed.

Use `stage.py --scanner INPUT --brain INPUT --companion INPUT --output NEW_DIR` with copies of the three installed directories. The Brain input is the Python package directory. Staging validates every original and candidate hash, compiles Python and checks JavaScript syntax. A changed input requires review. Staging never installs files or controls services.

For local tests put the candidate root and its scanner directory on PYTHONPATH. Run `verify_rules.py` and `verify_delivery.py FIXTURE` with Python and psycopg, PostgreSQL tools and Node. FIXTURE is a flat copy of the patched scanner with signal-log.cjs and companion_history.py added. The delivery test creates and stops its own private Unix socket cluster. Run `node verify_companion.cjs PATH_TO_PATCHED_COMPANION_SRC` with the Companion dependencies present.

After publication approval, compare the production hashes again, preserve backups, coordinate the existing workers at cutover and apply delivery.sql once as the local application owner. Install the staged files under the corresponding source roots with original ownership. Check the live manifest, service health and read-only delivery evidence. Never poll a trading feed as a smoke test because releasing approvals writes records. Do not replay prior attempts. Roll back all three file sets together if verification fails and retain the evidence.

## Four daily checks after deployment

Schedule a separate read-only check at 24, 48, 72 and 96 hours from the installation marker. Run source_audit.sql with the corresponding day number. Reconcile the whole window against actual Companion signal log identities, received signals, rejections, demo and challenge attempts, Bybit demo fills and simulated positions including closed ones. Match approval, signal and entry references, source, symbol, strategy, side and time. Include late outcomes from previous days. Require a single matching approval and timely consumption for each automated entry. Report attempted bypasses, missing evidence, unexpected sources, duplicate use and unapproved entries in Israel time. An approval or submission alone does not establish a position. Report incomplete windows or no events as inconclusive. Stop this check after four reports. Leave ongoing entry and timing audits active.
