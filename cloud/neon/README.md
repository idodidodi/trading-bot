# Optional configuration service

Staged on codex/neon-free. No target or paid fallback is configured.
Only a dedicated Neon Free project and Cloudflare Workers Free account are in
scope. Verify both plans and available quotas before connecting. Never enable
paid overflow. Preserve the existing Clerk tenant, installation UUID and
Pages project. Existing builds omit DASHBOARD_CONFIG_ORIGIN and use Linux.

## Scope

The single managed_config record contains assets, providers, symbols, strategies,
timeframes, overrides, reports, stock screens, scanning cadence, exclusion lists,
portfolio and watchlist settings. The compiler imports the existing SQL validators
from a clean fixture. See schema.py for the exact route and table list and
../../TELEGRAM_ALERT_LOGIC.md for notification semantics. Clerk identity
mappings and UUIDs are seeded once. Neon is authoritative for settings access.
The Worker verifies the JWT and the active Clerk session on every request.
A Clerk failure denies access. No Linux check is required for cloud settings.
A Linux outage removes optional coverage and sessions. Runtime actions still
need Linux.

Revoke settings access FIRST in Neon via revoke.sql using the application UUID.
This serializes against settings writes and persists outside the replicated
tables. Also revoke Clerk sessions and Linux access for a full offboarding.
A Linux-only membership change cannot immediately revoke cloud access during a
partition. Reconcile role and mapping changes in both databases before resuming
sync. Drift stops replication. Never use a cached permission for a cloud write.

Linux owns Colmex validation and publishes validated requests to Neon. The scanner
also generates managed_config revisions. The bridge detects these locally every
30 seconds while connected and publishes them if the cloud baseline still matches.
Local execution switches, token hashes, broker secrets, market data, scan state,
sessions and history stay on Linux. No local environment files are uploaded.
Review nested managed_config and route data before any seed. The sensitive key
check is defense in depth, not a guarantee against arbitrary embedded secrets.

## Disposable rehearsal

Use a fresh private Unix socket cluster with no TCP listener, PGHOST pointing at
its absolute socket directory, PGDATABASE=trading_bot_test, PGUSER and PGPORT set.
Use PostgreSQL 16 and Python with requirements.txt in this directory. Run here.

```sh
createdb trading_bot_test
createdb neon_fixture
python fixture.py
python schema.py | psql -X -d neon_fixture
python -m unittest -v test_sync
npm ci --ignore-scripts
npm test
node --test ../../web/*.test.mjs
```

fixture.py is test-only. The compiler exports schema and selected functions,
never data. Only use its output on a fresh empty dedicated database. It creates
config_gateway (one RPC), config_replica (limited replication), and no passwords.
Use the Neon direct endpoint with verified TLS and the system CA bundle for
psycopg. Set secrets through the hosting secret store. Never commit DSNs.

## Cutover prerequisites

* Compare the deployed SQL definitions to the compiled fixture, especially asset
  validation and the existing 100-entry add limit. Validate the actual production
  source separately because the scanner and dashboard branches differ.
* Rehearse on synthetic data with the provider first. Verify Neon role creation,
  TLS, cold starts, WebSocket recovery, Worker CPU, request sizes, ownership and
  revocation. Verify the live Linux API permissions before applying install-linux.sql as
  a database administrator in the reviewed target. It creates config_receiver and an authenticated enrichment RPC.
* Back up Linux. Pause configuration writers, including scanner-generated changes.
  Run seed-empty once under supervised temporary seed privileges with CONFIG_LOCAL_DSN,
  CONFIG_NEON_DSN and CONFIG_INSTALLATION. Check parity before releasing writes.
  If interrupted after cloud commit, reconcile manually before enabling the listener.
* Set Worker ORIGIN, ISSUER, INSTALLATION and secrets DATABASE_URL (config_gateway)
  CLERK_SECRET_KEY (session lookup) and SYNC_SECRET (random 32+ bytes). Bind a reviewed HTTPS hostname. No routes
  ship enabled. Use CONFIG_EVENTS=wss://<host>/changes, CONFIG_SYNC_SECRET and
  the two DSNs (config_receiver and config_replica) for sync.py listen on Linux.
  Use config-sync.service separately from the scanner. Set CONFIG_AUTHORITY=neon on the API and build
  Clerk Pages with DASHBOARD_CONFIG_ORIGIN=https://<host> only after parity checks.
* Monitor revisions, conflicts and free quotas. A write arms a delayed wake
  before commit and signals immediately after success. Reconnect subscribes before
  fetching state. An hourly audit catches missed events. No Neon connection stays
  open between checks. Local changes and real traffic can still prevent sleep.
  The checkpoint compares whole tables and rejects destructive divergence.
  Resolve conflicts under a write freeze with reviewed backups. Never reset the
  checkpoint to silence an error.
* Rollback requires freezing cloud writes and comparing both copies first. Restore
  the previous Pages build and Linux API mode only after reconciling pending edits.
  Stop the bridge and leave cloud data intact for review. Do not roll back runtime
  history. No deployment, seed or rollback is triggered by the build.

## Live verification and rollback

After staging passes, verify the Pages deployment SHA, build manifest and Clerk
origin, the Worker version, the API source hash and the running receiver unit.
In a signed-in browser, open Assets and Settings. Record My display → Compact
asset list, change only that checkbox and record the cloud revision. Check
`journalctl --user -u config-sync.service` for config_received and config_applied
at that revision, then query dashboard_display for just the test user's effective
compact flag and revision. Reload and restore the original value, verifying both
events and the database again. The applied event denotes a committed local copy,
not a scanner acknowledgement. Never test delivery or trading.

After reconciliation and shutdown, rollback-linux.sql disables new receiver
logins and restores the original API function. Terminate the receiver before
running it. Keep both backups. Restore the old Pages build, API source and
environment, and check normal health. The rollback retains data, including the
checkpoint. Reinstallation therefore requires a reviewed recovery procedure.
