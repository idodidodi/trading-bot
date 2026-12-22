# Isolated numeric scoring

The active policy for this release is numeric-wyckoff-priority-v4.
Every new live detected signal starts at 5/10. Only for standard Pin Bars and RSI, a same-feed,
same-direction match in either order adds one point to the later signal.
For a standard Pin Bar in the 4–6 stage window, bullish Markdown or
bearish Markup overrides confluence and subtracts one from the base of five.
The decision retains any matched RSI parent for audit. Bullish Markup or
bearish Markdown adds one when no confluence bonus applies. Missing and
unclear stages preserve the ordinary baseline or confluence score.
No extra penalties or stacking. No conversion of old ratings. No thresholds or writes
to the original signal, account, notification, trade or feedback systems.
Neither the legacy Brain nor its dashboard is required or updated.

The CLI uses BRAIN_NUMERIC_DATABASE_URL. Run python -m brain.numeric with
one command from the service directory.

* once initializes the floor at the current committed cursor on first use.
  Subsequent calls process up to 500 events. A stream gap aborts the batch.
* run uses the same path and checks the clock every five seconds when caught
  up. It consumes no shared subscription and adds no triggers to the producer.
* recent prints the last 25 decisions for an operator, including invalidation
  status. This is a private feed-wide service log, with no user-facing API.

The service saves only the initial decision and records invalidation
separately. An update or a late parent cannot rewrite decision-time evidence.
Source lookup mirrors candle_strategy.scan and uses the original saved
pin_bar_signals payload. Missing, malformed, mismatched and explicit Unclear
stages are distinguishable. No candle analysis or message parsing is used.

The approved window is strictly positive and at most 3,600,000 ms
between signal timestamps, including exactly one hour. Only an earlier, still valid, same-feed,
same-side counterpart within the window can qualify. The nearest wins across
timeframes. A standard pin can incur the opposing stage deduction even with an RSI parent. Scores saturate at 1 and 10. Each decision stores the applied settings and parent ID.

## Upgrade from v3

Preserve the checkpoint and existing decisions. Only new detections use v4.
There is no schema migration.

## Upgrade from v2

For an existing installation apply expand-strategies.sql once as the schema
owner. Verify the decision constraint and keep the same checkpoint. Replace
only the numeric service code. Existing decisions retain their policy version.
The Companion candidate reads decisions separately for Bybit demo entries.
A rollback may restore the v2 worker without removing additional rows or
narrowing the constraint. The following provisioning instructions are only
for a fresh installation.

## Release boundary

Before deployment verify the intended trading_runtime database on trading-linux,
source contract and table ownership, login membership and grants, no existing
consumers, subscriber or dashboard access to brain_numeric, no default grants
or triggers exposing the new tables, and the reviewed service artifact.
Do not install the star worker, feedback extension or any scanner for this.

After explicit authorization only, provision a dedicated unprivileged login
brain_numeric_worker. Apply numeric.sql then numeric-grants.sql as the database
administrator, inspect effective permissions and check the actual source
clock. Deploy only brain/numeric.py to /opt/brain-numeric/brain with its own
.venv (Python 3.11+ and psycopg 3). Configure the loopback DSN in root-only
/etc/trading-bot/brain-numeric.env. Install brain-numeric.service as a system
unit. Verify the floor and wait for a naturally occurring new live detection.
Match its cursor, ID, frozen evidence and score against the policy
using recent. Check that only post-floor detections contribute, including
during the first hour. Inspect effective schema and table access for every
Companion, broker, scanner, Telegram, feedback and dashboard login. Confirm
no access, role inheritance, external publications, application triggers,
dependent views or consumer configuration referencing the numeric tables.
Compare subscription state, service process start times and delivery and
execution logs before and after activation for unintended changes. Do not inject production fixtures.

Rollback stops and disables only brain-numeric.service and disables its
dedicated login. Preserve the private checkpoint and decisions. A restart
continues from that cursor, without rewriting decisions or notifying anyone.

Run python -m unittest brain.test_numeric brain.test_shadow from the repository
root with PostgreSQL tools available. Both clusters use temporary Unix sockets.
