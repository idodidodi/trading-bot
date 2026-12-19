# Signal Brain — shadow worker

This independently started Python process uses the Trading Signals v1 outbox.
It has no exchange client, Telegram integration or authority to open trades.
Companion does not consume its output yet. Existing feeds continue unchanged.

## Local verification

From the repository root run `python -m unittest brain.test_shadow` with
psycopg 3 and PostgreSQL 16 tools on PATH. The test creates a private
Unix-socket cluster and runs the real publisher and worker.

## Operation

Apply `brain/install.sql` once as the outbox owner after the signal schema
exists. This attaches an AFTER INSERT notification trigger to the producer.
Review notification queue capacity before enabling on a shared database.
Use a dedicated worker login with schema usage, SELECT on
`bot_runtime.signal_events`, SELECT and UPDATE on `brain.checkpoint`, and
SELECT, INSERT and UPDATE on `brain.signals`. Run `python brain/worker.py`
with its connection string in `BRAIN_DATABASE_URL`. No role grants or service
activation are performed by this package.

The first start reads from cursor 1, including prior live events. A gap or
unsupported contract stops processing for inspection. Each committed batch
updates the checkpoint and emits an empty `brain_shadow_ready` notification.
Subscribe before reading the current `brain.ratings` view and refresh after
notifications or reconnects. This view is a snapshot, never a trade command
or a historical record of what was known at a past decision time.

The initial experiment assigns two stars to a live RSI or standard Pin Bar.
The later signal gets four when the other type occurred strictly earlier
within one hour on the same instrument source and side, across timeframes.
The nearest active match wins. Provisional RSI counts until invalidation.
Invalidation is terminal for that identity and removes its contribution to
other ratings. Replay and unrelated strategies advance the checkpoint only.
These ratings have no calibrated relationship to returns.

To disable, stop the worker and remove the wake trigger with
`DROP TRIGGER IF EXISTS brain_signal_ready ON bot_runtime.signal_events`.
Retain the checkpoint and projection together for recovery.
