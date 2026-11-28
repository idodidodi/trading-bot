> **Historical migration guide.** Current production uses Clerk for authentication
> and Linux-local PostgreSQL `trading_runtime` for all application data/settings.
> See `AGENTS.md` for the verified production endpoints and service paths. Do not
> apply the Supabase provisioning steps below to current production.

# Signal/execution separation notice — 2026-11-06

For this release, follow [SIGNAL_SERVICE_MIGRATION.md](SIGNAL_SERVICE_MIGRATION.md) before the historical Postgres guide below. Its paper-trading activation steps are superseded: the signal service cannot execute trades. Do not re-enable legacy execution. Telegram gates and routing remain owned here.

# Postgres installation guide

For the descending crypto Chase release, apply `cloud/kraken-intraday.sql` and then
`cloud/crypto-auto-chase.sql` after the existing `divergence-chasing.sql` setup.
Follow [the crypto Chase cutover notes](docs/crypto-auto-chase.md); automatic groups
remain disabled until the owner registers and enables their verified destination.

This guide has two parts: work you can do on your **Mac**, using your online-provider credentials, and work that must execute on the **remote Linux machine**. You can run the Linux commands over SSH from the Mac; physical access is not required.

Keep Supabase administrator/service credentials on the Mac. Linux needs only its dedicated worker database login and the provider credentials used by the scanner. Use a separate installation directory and retain the existing Linux installation as a stopped fallback.

Use [main](https://github.com/idodidodi/trading-bot/tree/main). Replace `LINUX_USER`, `LINUX_HOST`, `INSTALLATION_UUID` and example paths with your actual values. Paths beginning `/home/LINUX_USER/` refer to Linux, even when you prepare their configuration on the Mac.

**Order:** Mac M1–M3 → Linux L1–L3 → Mac M4 for rehearsal. After rehearsal passes, prepare the production destination and worker credentials in M2, repeat the Linux connection test L2, then repeat Linux L3 and Mac M4 with fresh **final** snapshots. Then Mac M5 → Linux L4–L5 → Mac M6. Recovery responsibilities are in Mac M7 and Linux L6.

## Part 1 — On your local Mac

### M1. Prepare the checkout and migration tools

Use your existing checkout of the branch, or clone into a new directory:

```bash
git clone --branch main \
  https://github.com/idodidodi/trading-bot.git trading-bot-postgres-tools
cd trading-bot-postgres-tools
python3 -m venv "$HOME/.local/share/trading-pg-migration-venv"
"$HOME/.local/share/trading-pg-migration-venv/bin/pip" install -r requirements-runtime.txt
MIGRATION_PY="$HOME/.local/share/trading-pg-migration-venv/bin/python"
```

The dependencies are in [requirements-runtime.txt](https://github.com/idodidodi/trading-bot/blob/main/requirements-runtime.txt). Run the Mac commands below from this checkout. Set `MIGRATION_PY` again when opening a new terminal.

Preserve the current dashboard deployment ID and Edge Function sources/settings through your online accounts. Take an administrator database backup before production changes. The Linux executable, data and service backup must be collected on Linux in L3.

### M2. Prepare Supabase and the Linux worker credentials

Use a separate Supabase project/database for rehearsal. Each destination supports one worker installation UUID and needs the existing dashboard schema, Auth users, installation ownership and sharing permissions.

Include the current [RSI + PB dashboard prerequisite](https://github.com/idodidodi/trading-bot/blob/main/cloud/rsi-pb.sql) when provisioning a fresh rehearsal database. Preserve the deployed production prerequisites and defaults. The runtime scripts install schema version 2, including `rsi_pb_state`, `rsi_pb_pending` and `rsi_pb_signals`; import their saved IDs, versioned waits and baselines without resetting them.

From the Mac, using the SQL editor or an administrator connection, apply these files **in order**, after the existing dashboard migrations:

1. [postgres-runtime.sql](https://github.com/idodidodi/trading-bot/blob/main/cloud/postgres-runtime.sql)
2. [postgres-dashboard.sql](https://github.com/idodidodi/trading-bot/blob/main/cloud/postgres-dashboard.sql)
3. [postgres-worker-role.sql](https://github.com/idodidodi/trading-bot/blob/main/cloud/postgres-worker-role.sql)

These files can be reapplied. Do not subsequently apply older dashboard migrations over them. Keep runtime activation disabled during import.

For Kraken 5m/15m/30m support, apply `cloud/kraken-intraday.sql` after the dashboard migrations above, including when upgrading an existing Postgres runtime. It can be reapplied and enables validation of these intervals without changing asset selections or alert baselines. Deploy the matching worker and dashboard source together. Other API providers retain their existing intervals; CSV fixtures may use the new intervals. This prerequisite does not install automatic or manual Chase watch coordination.

The worker-role script creates `trading_worker` without login access. In **psql on the Mac** (the `\password` command is not SQL-editor syntax), enable login and set its private password interactively:

```sql
ALTER ROLE trading_worker LOGIN;
\password trading_worker
```

Obtain the dedicated role's username, IPv4 hostname and port for the **shared SESSION pooler** from Supabase Connect. Transaction pooling is unsupported. Use `sslmode=verify-full` with the appropriate trusted CA certificate. Do not give Linux a database-owner or Supabase service-role credential.

Prepare a separate Linux environment file on the Mac using the [worker template](https://github.com/idodidodi/trading-bot/blob/main/.env.postgres.example):

```bash
mkdir -p "$HOME/.config/FamilyTradingBotPostgres-preparation"
chmod 700 "$HOME/.config/FamilyTradingBotPostgres-preparation"
cp .env.postgres.example "$HOME/.config/FamilyTradingBotPostgres-preparation/worker.env"
chmod 600 "$HOME/.config/FamilyTradingBotPostgres-preparation/worker.env"
```

Edit this file with the worker URL and required provider credentials. URL-encode special characters in the URL password. Use the **Linux** paths for `DATA_DIR` and the URL's `sslrootcert`, for example:

- Data: `/home/LINUX_USER/apps/trading-bot-postgres/data`
- CA: `/home/LINUX_USER/.config/FamilyTradingBotPostgres/supabase-ca.crt`

Download the server root certificate from Supabase Database Settings as described in the [Supabase SSL instructions](https://supabase.com/docs/guides/database/psql). The system or certifi CA bundle alone may not trust Supabase's pooler. Save the trusted certificate as `supabase-ca.crt` beside the prepared environment file. Keep `DRY_RUN=true` and `PAPER_TRADING_ENABLED=false`. Do not reuse the fallback environment file or commit any credentials.

A successful connection from the Mac does **not** establish connectivity from Linux; L2 is still required. When moving from rehearsal to production, provision the production role/schema here, update only the new worker environment/CA files, transfer them securely to Linux, and repeat L2 against production. Do not alter the fallback configuration or repeat the new-directory setup over existing files.

### M3. Transfer reviewed code and worker configuration

Make an archive of committed source. It excludes untracked environment files and local databases:

```bash
git archive --format=tar --output="$HOME/trading-postgres-source.tar" HEAD
chmod 600 "$HOME/trading-postgres-source.tar"
scp "$HOME/trading-postgres-source.tar" LINUX_USER@LINUX_HOST:trading-postgres-source.tar
scp "$HOME/.config/FamilyTradingBotPostgres-preparation/worker.env" \
  LINUX_USER@LINUX_HOST:trading-postgres-worker.env
scp "$HOME/.config/FamilyTradingBotPostgres-preparation/supabase-ca.crt" \
  LINUX_USER@LINUX_HOST:trading-postgres-ca.crt
```

Only transfer the dedicated worker credentials. Leave administrator credentials, management tokens and database backups on the Mac. Continue with Linux L1–L3 before importing anything.

### M4. Receive snapshots, rehearse and perform the final import

After Linux L3 has produced the snapshots, copy them to a protected Mac directory:

```bash
SNAPSHOT_SET=rehearsal
MIGRATION_DATA="$HOME/trading-postgres-migration/$SNAPSHOT_SET"
mkdir -p "$MIGRATION_DATA"
chmod 700 "$MIGRATION_DATA"
scp -r "LINUX_USER@LINUX_HOST:postgres-migration-snapshots/${SNAPSHOT_SET}/." "$MIGRATION_DATA/"
```

For rehearsal, restore an authorized consistent export of hosted records, routing, feedback, CSV reports and outcomes into the disposable project too. Empty hosted data does not exercise reconciliation of your actual hosted edits.

Set `TRADING_MIGRATION_URL` in the Mac terminal for the destination administrator connection. Keep it separate from the Linux worker URL. Use Mac certificate paths for this administrator connection, rather than the Linux paths in the worker file. A protected libpq service/password file avoids passwords in command arguments; for example, the setting can be `service=trading_migration sslmode=verify-full`.

Use the [migration tool](https://github.com/idodidodi/trading-bot/blob/main/scripts/migrate-postgres.py). For rehearsal, the destination is the disposable project. **Only for the final import**, select the production destination, set `SNAPSHOT_SET=final` and rerun the receiving block above to copy the fresh Linux `final` directory, then repeat the commands below. Do not reuse the populated rehearsal database as production. Confirm the stopped-writer requirements in L3 before passing `--writers-stopped`.

After receiving the Linux snapshots, run the plan against the rehearsal destination:

```bash
"$MIGRATION_PY" scripts/migrate-postgres.py plan \
  --source "${MIGRATION_DATA}/signals.snapshot.sqlite3" \
  --tiingo "${MIGRATION_DATA}/tiingo.snapshot.sqlite3" \
  --sender "${MIGRATION_DATA}/sender.snapshot.sqlite3" \
  --history-dir "${MIGRATION_DATA}/historical-2020" \
  --installation INSTALLATION_UUID --output "${MIGRATION_DATA}/plan.json"
```

Repeat `--history-dir` for every historical CSV directory. The plan makes no destination writes and exits with code 2 when conflicts need review. Protect its output because it contains private evidence and comments.

Create a local `resolutions.json` mapping each reported conflict key to `"local"` or `"hosted"`, for example:

```json
{"managed_config:1":"hosted"}
```

Review each decision, especially hosted configuration and feedback edits. Both originals of conflicting edits remain in migration audit history. Resolve every reported conflict before importing.

CSV candle conflict keys include `:csv:DIRECTORY/FILENAME`. For those keys, `local` selects that CSV row and `hosted` retains the candle already accumulated from the database or earlier files. Review each file's decision separately, especially a partial first week.

```bash
"$MIGRATION_PY" scripts/migrate-postgres.py import \
  --source "${MIGRATION_DATA}/signals.snapshot.sqlite3" \
  --tiingo "${MIGRATION_DATA}/tiingo.snapshot.sqlite3" \
  --sender "${MIGRATION_DATA}/sender.snapshot.sqlite3" \
  --history-dir "${MIGRATION_DATA}/historical-2020" \
  --resolutions "${MIGRATION_DATA}/resolutions.json" \
  --installation INSTALLATION_UUID --writers-stopped \
  --output "${MIGRATION_DATA}/import.json"
"$MIGRATION_PY" scripts/migrate-postgres.py verify \
  --source "${MIGRATION_DATA}/signals.snapshot.sqlite3" \
  --tiingo "${MIGRATION_DATA}/tiingo.snapshot.sqlite3" \
  --sender "${MIGRATION_DATA}/sender.snapshot.sqlite3" \
  --history-dir "${MIGRATION_DATA}/historical-2020" \
  --resolutions "${MIGRATION_DATA}/resolutions.json" \
  --installation INSTALLATION_UUID --output "${MIGRATION_DATA}/verify.json"
```

Require **zero conflicts and zero mismatches**. Review counts, original finding IDs, feedback revisions, configuration, schedules/baselines, pending deliveries and paper client order IDs. Re-run the import with a new report filename against the same disabled destination; it must verify without duplicating records.

Keep snapshots unchanged. If an import loses its connection during COMMIT, do not assume it rolled back: rerun verify/import with the same inputs to inspect its durable receipt. Large imports retain migration material in memory, so allow sufficient RAM.

### M5. Prepare the hosted dashboard and activate routing

After the final production import verifies successfully, deploy the [backtests Edge Function](https://github.com/idodidodi/trading-bot/tree/main/cloud/functions/backtests) from the Mac using your Supabase deployment credentials. Apply the SQL prerequisites first, deploy this function **before activation**, and preserve its existing authentication settings. Hosted backtests remain independent of Linux.

Inspect held work and broker journal states through your administrator connection:

```sql
select queue,count(*) from bot_runtime.migration_holds group by queue;
select id,payload::jsonb->>'state' from bot_runtime.paper_trades;
```

Keep pending work held until each identity has been reviewed. Do not reset baselines, erase delivery history or bulk-release messages. Reconcile ambiguous paper submissions through your broker account before allowing new orders.

Activate routing while leaving external effects paused:

```sql
update bot_runtime.runtime_control
set enabled=true,effects_enabled=false where id=1;
```

From the Mac browser, verify owner/shared-account access, paginated strategy histories, saved feedback/configuration, candles, follow-ups and a hosted replay while Linux remains stopped. Then continue with Linux L4–L5.

For an optional local browser server, run [dashboard_server.py](https://github.com/idodidodi/trading-bot/blob/main/dashboard_server.py) from the Mac checkout:

```bash
python3 dashboard_server.py
```

It uses public Supabase configuration and authenticated APIs; it needs no worker database credentials and starts no scanner. Add the loopback origin to Supabase's authorized redirect URLs when using emailed sign-in links.

### M6. Authorize external effects after the Linux dry run

After Linux L5 passes and you have reviewed findings and broker state, arrange the desired delivery/paper flags on Linux. Enable the database effects gate from the Mac:

```sql
update bot_runtime.runtime_control set effects_enabled=true where id=1;
```

Then restart the Linux service as described in L5. Release only individually reviewed work, for example:

```sql
delete from bot_runtime.migration_holds
where queue='notification_queue' and key='EXACT_REVIEWED_ID';
```

Cancel unwanted legacy work by updating its status while retaining history, then remove its hold. Dry-run alerts are recorded as `dry-run` and are not automatically resent after delivery is enabled.

Telegram delivery can repeat a message after an ambiguous timeout/crash; it is not exactly once. Keep ambiguous broker submissions under reconciliation rather than blindly retrying them. Manual Telegram tests send actual messages, so avoid them during a no-message rehearsal.

### M7. Handle online recovery and produce recovery exports

Coordinate with Linux L6 to stop workers. From the Mac, pause dashboard writes, disable both runtime flags and take an administrator backup:

```sql
update bot_runtime.runtime_control set enabled=false,effects_enabled=false where id=1;
```

Before new writes/effects, you can restore the preserved dashboard/Edge Function release and coordinate restarting the untouched fallback in L6. **After new writes, orders or alerts, a branch rollback is insufficient; prefer repairing Postgres.**

For post-write recovery, compare every paper client ID, submission, exit, cancellation, fill and position against Alpaca through your online credentials. Record accepted Telegram message IDs and ambiguous attempts. Only after reconciliation, use the [recovery export command](https://github.com/idodidodi/trading-bot/blob/main/scripts/migrate-postgres.py) on the Mac:

```bash
"$MIGRATION_PY" scripts/migrate-postgres.py rollback-export \
  --source "$HOME/trading-postgres-migration/final/signals.snapshot.sqlite3" \
  --installation INSTALLATION_UUID --writers-stopped --broker-reconciled \
  --output "$HOME/trading-postgres-recovery"
```

Use a baseline matching the preserved release's [supported recovery schema](https://github.com/idodidodi/trading-bot/blob/main/migration/legacy-schema.sql) and verify it matches the captured current production release, including RSI + PB tables. Review the generated manifest and `unmapped-history.json` before securely transferring the recovery directory to Linux. It leaves the original fallback untouched, disables paper execution in the recovery copy and cancels held work in that copy.

Some hosted-only archived findings and newer hosted IDs/outcomes cannot be displayed or attached to feedback by the old release. They remain preserved in Postgres and the recovery archive. Older fallback schemas need a reviewed conversion. `--broker-reconciled` is your attestation, not an automated live broker check; ambiguous Telegram acceptance remains uncertain. If these limitations prevent safe recovery, leave the fallback stopped and repair Postgres.

## Part 2 — On the remote Linux machine

Run these commands in an SSH session to Linux. Testing Linux networking, reading its live database files, stopping its processes and installing/managing its service must happen there.

### L1. Receive the files without touching the existing installation

On Ubuntu/Linux Mint, install Python venv support if needed: `sudo apt install python3-venv`.

After Mac M3, create new source/configuration directories and unpack the source archive:

```bash
mkdir -m 700 "$HOME/postgres-migration-source"
mkdir -p "$HOME/.config/FamilyTradingBotPostgres"
chmod 700 "$HOME/.config/FamilyTradingBotPostgres"
test ! -e "$HOME/.config/FamilyTradingBotPostgres/worker.env"
tar -xf "$HOME/trading-postgres-source.tar" -C "$HOME/postgres-migration-source"
mv "$HOME/trading-postgres-worker.env" "$HOME/.config/FamilyTradingBotPostgres/worker.env"
mv "$HOME/trading-postgres-ca.crt" "$HOME/.config/FamilyTradingBotPostgres/supabase-ca.crt"
chmod 600 "$HOME/.config/FamilyTradingBotPostgres/worker.env"
cd "$HOME/postgres-migration-source"
```

The source directory must be new. Verify the prepared environment uses this machine's actual home/data/CA paths. Keep the existing installation and its credentials separate.

### L2. Test connectivity from Linux before installing the application

Use the [read-only connection test](https://github.com/idodidodi/trading-bot/blob/main/scripts/test-postgres-connection.py):

```bash
python3 -m venv /tmp/trading-pg-preflight
/tmp/trading-pg-preflight/bin/pip install 'psycopg[binary]>=3.2,<4'
/tmp/trading-pg-preflight/bin/python scripts/test-postgres-connection.py \
  --env-file "$HOME/.config/FamilyTradingBotPostgres/worker.env"
```

Require a successful verified-TLS connection. The script reports handshake/query latency without printing credentials or changing schema/data. Correct Linux DNS/IPv4 access, firewall, pooler username/password or CA configuration before proceeding. Do not treat a successful Mac test as a substitute.

### L3. Preserve the fallback, stop writers and create snapshots

Record the actual old service/process names and autostart/update mechanisms. Useful discovery commands are:

```bash
systemctl --user list-units
systemctl list-units
pgrep -af FamilyTradingBot
```

Save the executable/source, environment, service/autostart definitions and data. Stop and disable the actual old workers, timers, autostarts and updater/installer processes. Also stop workers on any other machine. Retain the old installation intact and record how to restart it.

For the final production snapshots, coordinate with the Mac to pause dashboard edits and hosted replay/CSV jobs and let in-flight requests finish. All source writers must remain stopped through final import and cutover. A rehearsal snapshot is not a final snapshot.

Prepare the [migration tool](https://github.com/idodidodi/trading-bot/blob/main/scripts/migrate-postgres.py) locally; snapshot creation needs no administrator database credentials:

```bash
python3 -m venv /tmp/trading-pg-migration
/tmp/trading-pg-migration/bin/pip install -r requirements-runtime.txt
SNAPSHOT_SET=rehearsal
SNAPSHOT_DIR="$HOME/postgres-migration-snapshots/$SNAPSHOT_SET"
mkdir -p "$SNAPSHOT_DIR"
chmod 700 "$SNAPSHOT_DIR"
```

For the final pass, set `SNAPSHOT_SET=final` and rerun the directory assignment/creation commands so the new snapshots go into a separate `final` directory. Replace the old-data paths below with the actual paths discovered on this machine:

```bash
/tmp/trading-pg-migration/bin/python scripts/migrate-postgres.py snapshot \
  --source /path/to/old/data/signals.sqlite3 \
  --output "$SNAPSHOT_DIR/signals.snapshot.sqlite3"
/tmp/trading-pg-migration/bin/python scripts/migrate-postgres.py snapshot \
  --source /path/to/old/data/tiingo-cache.sqlite3 \
  --output "$SNAPSHOT_DIR/tiingo.snapshot.sqlite3"
/tmp/trading-pg-migration/bin/python scripts/migrate-postgres.py snapshot \
  --source /path/to/old/data/telegram-sender.sqlite3 \
  --output "$SNAPSHOT_DIR/sender.snapshot.sqlite3"
```

Use this backup API rather than copying a running WAL database as an ordinary file. Omit cache/sender arguments only if the files do not exist. Include every existing Tiingo budget file, including other old workers sharing the same provider credential; use distinct snapshot filenames and repeated `--tiingo` arguments on the Mac.

Copy every required historical CSV directory into `SNAPSHOT_DIR`, preserving its name, such as `historical-2020`. Include any required source manifests. The Mac can now receive these files and perform M4; it does not need SSH access to live SQLite files while importing.

After a completed rehearsal, you may deliberately resume the old installation while preparing the final maintenance window. Stop it again and take fresh final snapshots before production import.

### L4. Prepare the new application directory

After the final import, run the [installation preparation script](https://github.com/idodidodi/trading-bot/blob/main/scripts/prepare-postgres-install.sh):

```bash
mkdir -p "$HOME/apps"
bash scripts/prepare-postgres-install.sh \
  "$HOME/apps/trading-bot-postgres" \
  "$HOME/.config/FamilyTradingBotPostgres/worker.env"
```

The application destination must not exist. The script copies the application, creates separate dependencies and leaves services stopped.

Copy required raw CSV inputs into the new tree and coordinate reviewing their configured paths from the Mac. Do not copy SQLite databases, WAL/SHM files or the old environment file into the new installation. Automatic updates are disabled; keep old startup/update mechanisms separate.

### L5. Start the new worker in dry-run mode

Wait until Mac M5 has activated routing with `effects_enabled=false` and verified the dashboard. Confirm the Linux environment still has `DRY_RUN=true` and `PAPER_TRADING_ENABLED=false`.

Adapt the [systemd service template](https://github.com/idodidodi/trading-bot/blob/main/scripts/trading-bot-postgres.service.example) into a **new** unit at `~/.config/systemd/user/trading-bot-postgres.service`. Replace every absolute path. Confirm the old worker/autostart remains disabled, then run:

```bash
systemctl --user daemon-reload
systemctl --user start trading-bot-postgres.service
journalctl --user -u trading-bot-postgres.service -f
```

Alternatively, run the [application entrypoint](https://github.com/idodidodi/trading-bot/blob/main/platform_app.py) in the foreground:

```bash
TRADING_BOT_ENV=prod \
TRADING_BOT_ENV_FILE="$HOME/.config/FamilyTradingBotPostgres/worker.env" \
"$HOME/apps/trading-bot-postgres/.venv/bin/python" \
"$HOME/apps/trading-bot-postgres/platform_app.py"
```

Review Linux logs and coordinate checking findings from the Mac. Verify that only one worker installation is active. Do not enable boot startup until dry-run checks pass.

When ready for Mac M6, set the desired delivery/paper flags in the **new** environment file. After the Mac enables the effects gate, restart the new service:

```bash
systemctl --user restart trading-bot-postgres.service
```

Dry-run alerts are not automatically resent. Keep the old worker stopped throughout.

### L6. Stop or restore the worker during recovery

Stop the new service and prevent any automatic restart before Mac M7 disables routing and reconciles data:

```bash
systemctl --user stop trading-bot-postgres.service
systemctl --user disable trading-bot-postgres.service
```

Also stop any foreground or separately launched worker. Leave the old worker stopped until the Mac has confirmed whether a simple pre-write rollback is safe or has supplied a reviewed post-write recovery export.

For post-write recovery, restore copies from the reviewed export into a **separate recovery data directory**, configure the preserved release to use it, and keep the original fallback data unchanged. Keep the fallback updater/autostart disabled and its mirror credentials empty until intentionally reconciling the old dashboard store. Never restart stale original SQLite after Postgres has accepted new writes.

If the Mac's recovery review cannot account for required history or ambiguous external effects, keep both workers stopped and repair the Postgres installation instead.

### Daily SMA crossover upgrade

Apply `cloud/ma-cross.sql` after the existing runtime, worker-role and personal-Telegram migrations, before deploying the matching worker and dashboard. The migration is repeatable and preserves later asset opt-outs. Prepare the installation route with `scripts/configure-other-signals.py` (read-only by default); use `--apply` only with publication authorization. It sets the dedicated route from the ignored local group map and clears the same shared destination from other shared/personal route keys. Publish the UI with the existing Cloudflare `family-trading-bot` destination and update the existing Linux worker, without starting an additional scanner. Verify hosted settings, the daily signal endpoint, asset defaults, and the existing worker's coverage after publication without test alerts/orders. Signal semantics remain documented only in `TELEGRAM_ALERT_LOGIC.md`.

### Signals server-side filtering — 2026-11-28

The Clerk dashboard uses `/api/signal-query`, routed by `clerk_dashboard_api.py`
to `public.dashboard_signal_query(uuid,jsonb)`. Filters are structured JSON:
`strategy`, `asset`, `query`, `timeframe`, `direction`, `from`, `to`, `archived`,
and an optional `{time,id}` cursor. `catalog:true` returns only distinct asset
names. The SQL function checks installation membership and enabled runtime state;
viewers can read, and no client can select the underlying views/tables. Clerk
identity mapping and its transaction recheck remain unchanged.

Each page is at most 50 rows plus an internal lookahead. Live RSI and legacy
sources are filtered and limited independently before merging, avoiding the
backtest UNION/sort in `runtime_records`. Feedback and follow-up data are joined
only after pagination. Israel wall-clock minute bounds are inclusive, including
both occurrences of a repeated autumn minute. Scanner qualification, alert
routing and delivery rules are unaffected.

Publication order (requires the repository's explicit publication confirmation):

1. Apply `cloud/signal-query.sql` to **local production PostgreSQL on trading-linux**
   using the established administrative migration connection. This is additive;
   do not reapply the broad historical dashboard migrations.
2. Apply `cloud/signal-query-indexes.sql` with psql autocommit (`ON_ERROR_STOP=1`),
   outside a transaction. The 25 indexes build concurrently so scanner writes can
   continue. Verify all new indexes have `pg_index.indisvalid=true` and
   `indisready=true`. A failed concurrent build can leave an invalid index;
   inspect it and rebuild that specific index before continuing. `IF NOT EXISTS`
   alone does not repair an invalid index.
3. Install only the reviewed `clerk_dashboard_api.py` into the existing API working
   directory and restart **trading-bot-api.service**, using `systemctl --user`.
   Preserve the existing environment file, Clerk issuer/origins, restricted
   database role and service permissions. Do not restart/start a scanner.
4. Publish the reviewed static bundle to Cloudflare Pages
   `family-trading-bot-dashboard` / `app.family-trading-bot.dynv6.net`, retaining
   Clerk build configuration and production branch metadata `codex/clerk-auth`.
5. Verify exact source SHA/checks, API file hash, UI manifest, authenticated
   filtering for RSI and the other candle strategies, asset catalog, empty
   results, Israel date bounds, pagination and clearing filters. Measure cold
   and warm filter latency on the live page. Do not send alerts/orders.

Rollback: restore the prior UI deployment and API file, then restart only the
API service. The additive SQL objects can remain while diagnosing; no runtime
records or settings are migrated by this change.

Diagnostics: a bounded production read-only EXPLAIN of the old first-page view
query took 4,229 ms and processed backtest history/spilled temporary sorts.
A direct unindexed 4-hour SELECT took 418 ms. These are individual database
measurements, not full authenticated HTTP timings. A separate local synthetic
fixture (10,000 live + 3,000 legacy rows, roughly 1 KB evidence per live row)
measured five requests per case: medians 3.8 ms initial page, 3.17 ms 4-hour,
5.39 ms combined, 0.8 ms empty, 110.4 ms asset catalog and 2.48 ms old-date.
The catalog was 1,109 JSON bytes. Hardware and data differ; these numbers do not
constitute verified production speed after deployment.

Asset-catalog follow-up: `signal_asset_candidates(text)` walks the existing
symbol indexes once per distinct name. The catalog then checks for a visible
finding per candidate, preserving archived/deleted/unmapped exclusions without
hashing all evidence. No new indexes, scanner writes or delivery rules are
introduced. Reapply only `signal-query.sql`, then publish the corresponding UI;
the API Python file/service does not require an update or restart.
The UI shares/deduplicates its 60-second asset catalog cache by strategy and
archive mode, independently of the result filters. Refresh and finding-state
changes invalidate it. Asset/timeframe/direction choices apply immediately;
complete date input changes apply after native validation, and invalid ranges
stay in the editor without a request. The Apply filters button is removed.
A read-only production SELECT equivalent to the new catalog returned 168 names
in 52.069 ms (EXPLAIN execution time, 2026-11-28); the local 13,000-row fixture
catalog median fell from 110.4 ms to 3.6 ms. Neither figure includes browser/HTTP
latency. Verify the actual dropdown timing after publication.

### Other dashboard tabs: read optimization (2026-11-28)

Apply `cloud/dashboard-read-performance.sql` after the current runtime migrations.
It patches only the read branches in the existing `bot_runtime.api` dispatcher,
retaining its membership, runtime activation and editor checks. The new private
`backtest_page(text)` helper is not executable by public/anonymous/authenticated
roles. No API or scanner restart is needed. Keep a pre-apply dump of
`pg_get_functiondef('bot_runtime.api(uuid,text,jsonb)'::regprocedure)` for rollback.
Reapplying the migration is safe and unknown dispatcher anchors fail closed.

Publish the matching UI to Pages `family-trading-bot-dashboard` with the existing
Clerk public configuration. Deploy SQL first: the Clerk UI now uses `/api/overview`
for coverage and version status. Local/legacy UI keeps its existing endpoint.
Backtests retain their current URL and response format, sort options, pagination,
reviews, follow-ups and latest-report counts. Only the latest raw report is parsed;
legacy findings are used only when no saved run exists. Assets renders its main
controls without awaiting the separate Colmex response. Overview, Assets,
Backtests and the Colmex section show loading indicators.

Baseline live click/reload-to-content observations: Overview 5.60 s, Backtests
5.93 s, Logs 0.63 s and Assets 1.26 s. These include browser automation overhead
and are not isolated HTTP timings. Read-only production EXPLAIN measurements:
optimized Backtests page query 154.65 ms, scanner-status read 2.72 ms and
error-filtered logs 49.42 ms. These database measurements do not establish deployed
end-to-end latency; repeat live measurements after approved publication. No Logs
query change is warranted by this evidence. Settings version status benefits from
the same lightweight Overview endpoint.

Validation: disposable database comparisons against the previous Backtests query
cover all five sort fields in both directions across three pages, duplicate/latest
reports, archived/deleted rows, feedback/follow-ups and legacy/empty/null reports.
Access-control and migration-reapplication checks are included. The browser UI
regression covers a pending Colmex response without blocking main asset controls.
After publication, verify exact-SHA checks, Pages manifest, Overview coverage,
Backtests sorting/paging, Assets/Colmex readiness and unchanged Logs behavior.
Rollback UI first, then restore the saved dispatcher definition if needed.

### Colmex section loading (2026-11-28)

Apply `cloud/colmex-read-performance.sql` after the existing Colmex/runtime
migrations, then deploy the corresponding UI. It locates the current Colmex
wrapper in the API chain and adds the read-only `?view=requests` projection.
Back up that function's definition before applying. Reapplication is safe;
missing or ambiguous dispatcher anchors fail closed. No service restart is needed.

The compact response retains the current user's revision/requests, feed freshness,
selectable forex catalogue, terminal collection status, owner-disabled symbols
and Colmex coverage. Ordinary reads and all writes retain their original response
and validation. There is no new cache, privilege, locking or alert behavior.
The UI starts Colmex before awaiting Assets and keeps its independent loading and
error display. The existing local/legacy endpoint remains supported.

Read-only production diagnosis: Colmex status SELECT 0.027 ms; no advisory lock
wait observed. The previous UI serialized Assets then Colmex, and downloaded
107,266 bytes of all-provider coverage although Colmex needed 7,242 bytes.
The feed + coverage JSON measured 138,399 bytes before versus 10,715 bytes with
the compact projection (92% smaller), excluding the small per-user envelope.
Browser network tracing is unavailable in this session; these are database/body
measurements, not an isolated authenticated HTTP benchmark. Verify live readiness
after approval/deployment; the earlier 1.47-second measurement was navigation to
Colmex readiness, including the preceding Assets request.

Validation includes compact/full visible-data parity, per-user privacy,
unsupported-pair rejection, both response orderings (slow Colmex / slow Assets),
Clerk compact-route selection, and existing stale-feed/request validation tests.
Rollback UI first, then restore the backed-up Colmex wrapper definition.
