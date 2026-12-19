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

## Countertrend adjustment in shadow mode

Apply the updated install.sql before restarting the worker. The worker also
needs SELECT on bot_runtime.candle_cache and INSERT on brain.pin_momentum.
Existing projected signals are not backfilled. For each newly observed live
standard pin bar, the worker saves the trend once. The scanner writes the
cache before detection (scanner.py, managed_assets.cache_candles). The
pin's candle_at is its start (pin_bars.detect).

Use the last 20 cached bars for the exact feed and timeframe ending at or
before the pin's start. This measures available bars across session gaps,
without checking for missing intervals. A strong trend requires all three

- First to last close moves at least four median high-low ranges.
- Absolute net movement is at least 60% of total absolute close changes.
- At least 13 of the 19 changes agree with the net direction.

A bearish pin against a rise or bullish pin against a decline loses one
star (2 to 1 or 4 to 3). The view shows prior_momentum and explains the
deduction in reason. RSI ratings are unaffected, including later RSI
matches with these pins. Missing timing, insufficient or malformed price
history, zero median range and neutral trends cause no deduction. Later
cache changes do not revise the snapshot. Thresholds are experimental.

See [the personal feedback plan](feedback-plan.md).
