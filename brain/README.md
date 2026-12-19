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

## Private feedback and weekly review

This optional extension adds no scoring or alert rules. The page presents
25 recent active ratings. It freezes the first response per viewer and signal
(including the parent, momentum and machine stars), even if refreshed later.
“Shown” means served to the page, not proof the person read it. Good and Bad
record preferences. Clear removes the current vote from analysis. Old edits
and notes remain in the private vote history. Bump the display version when
a future change to scoring is explicitly approved.

The deterministic weekly reviewer uses the last complete Monday–Sunday UTC
week and the preceding four weeks. It assigns each setup once by latest edit
time, or first display for untouched cards. Cleared votes count as skipped.
Invalidation reflects signal state at review time. Reports are immutable per
week and viewer. The page shows the latest available report. No report is
created after five weeks without activity. Correlation is Spearman's rho
with tied ranks and Bad=0, Good=1. It is undefined with no variation.

The report highlights Bad at 3+ stars and Good at 1–2 stars. Within the
same strategy, side, timeframe, momentum and star level, at least 4 in 5
disagreeing votes (minimum 5 observations) prompt a one-star what-if
question. These are report heuristics, not trading criteria. The reviewer
does not use an external model, send messages or apply changes. Discuss
any proposal separately and obtain explicit approval first.

### Installation after publication approval

1. Verify the active Clerk gateway, role permissions, runtime installation
   and shadow worker. Apply brain/feedback.sql as dashboard function owner
   after brain/install.sql and the current dashboard migrations. It wraps
   public.dashboard_api and delegates unrelated calls unchanged. Apply last
   and never reinstall over a subsequent wrapper without checking the chain.
2. Use a dedicated restricted login with only USAGE on schema brain, SELECT
   on brain.review_input and INSERT on brain.reviews. Supply its loopback
   BRAIN_REVIEW_DATABASE_URL via root-only /etc/trading-bot/brain-review.env.
   Install brain/reviewer.py under /opt/brain-review/brain and a Python 3.11+
   environment with psycopg 3 under /opt/brain-review/.venv, readable by
   the systemd dynamic user. Install the service and timer as system units.
   Enable only the timer for Monday 06:00 UTC. Stop and disable the timer
   to suspend reports. No scanner process is needed for review.
3. Overlay only brain/dashboard/ as /brain/ in the active Clerk Pages build.
   Keep its /web/config.js and /web/clerk-session.js. Use the direct /brain/
   URL. Do not replace the Clerk site with this branch's legacy web bundle.

Run python -m unittest brain.test_shadow using a private disposable cluster.
Run node brain/test_dashboard.cjs with Playwright and Chrome for a mocked
Clerk browser test. Neither test requires a production connection.
