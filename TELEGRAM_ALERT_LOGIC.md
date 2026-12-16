## RSI + PB direction expansion — last reviewed 2026-12-15

## Main demo private follow-ups — last reviewed 2026-12-16

Local change, disabled until activation. On 2026-12-16 Linux applied revision 69
had disabled VELO entries for WLFI, ICP and TAO. STRK's separate PF_STRKUSD entry
was active. Do not enable the VELO entries or change the existing Telegram routes.

- Inside the existing scanner worker, MAIN_DEMO_FOLLOWUPS=1 and an enabled
  bot_runtime.main_demo_routes row with a fresh since_ms are both required.
  Only PF_WLFIUSD, PF_ICPUSD and PF_TAOUSD can enroll. The first complete
  snapshot of each activation establishes a baseline without historical triggers.
  Use a new since_ms on reactivation. The private worker fetches Kraken perpetual
  trade candles after each 5m close with a five-second publication allowance,
  retries failures after 20 seconds, and rejects bad or incomplete history.
  History uses 6,000 completed bars with incremental updates. A gap over 1,200
  bars starts a new baseline. No partial-candle cancellation or volume filters.
- UTC 1h and 4h parents use the shared standard EMA pin bars and provisional
  regular RSI(3). Both directions qualify. Watches begin after the parent
  closes and follow the same completed-bar cancellation rules in
  alert_followups.cancellation. Cancellation wins over a first same-direction
  provisional regular 5m RSI(3) divergence. There is no normal watch expiry.
- Both kinds and parent frames sharing a source, 5m close and direction produce
  one private event, retaining all parents. Cursor, watch transitions and event
  insertion commit together. No Telegram eligibility, notification queue,
  delivery reservation, personal route, group, sound or delivery retry is used.
- Companion reads only active events via SSH every 15 seconds. The local
  main-demo-followups.json opt-in requires an independently verified main
  demo owner hash and activation time. Reject duplicates, preactivation signals,
  signals older than ten minutes, pause or exposure conflicts and incorrect
  ownership. No shared Telegram feed, automatic evaluation fallback or live
  destination. Existing demo size and position caps apply. The entry includes
  a protective stop, followed by native full-position TP and SL at 0.5% from
  actual fill rounded to tick. No trailing, partial, RSI or time exit on this
  route. No signal or divergence notification is sent for these entries.

Sources in this change include scanner.py (scanner_worker), main_demo_followups.py
(worker, evaluate, advance, persist, export), cloud/main-demo-followups.sql,
and Companion src/main-demo-feed.cjs, demo-trading.cjs, position-monitor.cjs,
hyro-auto.cjs and main.cjs. Production activation has not been verified.

Shared engine 1.0.1 and scanner rule `rsi-pb-v1-73d469183e3467f6`
accept either pinbar direction after a provisional regular RSI divergence.
Only the immediately following expected closed candle qualifies. Its dominant
wick must exceed twice the body and the opposite wick must be at most 66% of
the dominant wick. No EMA alignment, close, or touch condition applies.
The signal follows RSI. Saved results include `pinbar_direction` and
`pinbar_relation` (same or opposite). Telegram and dashboard labels compare
the two directions, including for older records without a relation field.

Existing routing, deduplication, catch-up suppression and downstream subscription
policies remain in effect. New same-direction signals enter the existing live
signal stream. A rule change retires stale pending setups and starts a fresh
RSI + PB baseline without historical alerts. Standalone Pin Bars retain their
rules and version. The previous Linux 1.0.0 release required opposite directions.

Sources: shared `family_strategies/rsi_pb.py` (load_rules, direction, qualify),
scanner `rsi_pb.py` (scan, retain_pending, message), and
`cloud/functions/csv-backtests/rsi-pb-engine.mjs` (detectRSIPB).

## Current Portfolio replacement — verified 2026-12-13

Last reviewed 2026-12-13. PostgreSQL managed revision 69, applied 69, replaces
NDAQ, MSI, HD, ALK and AMAT with PAXGUSD alone for Current Portfolio (-5276778238).
The five previous assets remain configured globally. The Alpaca extended-hours
flag remains true, so the router can accept 1h, but PAXGUSD scans only 4h, daily,
weekly and monthly. The previous equities no longer qualify for portfolio-specific
extended sessions. New enrollment 1797154832.773843 excludes earlier confirmations.

Kraken PAXG/USD spot established 4h and daily baselines with 720 bars each and
weekly with 372. Twelve Data returned Binance PAXG/USD monthly, 55 closed bars
of 64 needed for the reported strategy. Monthly alerts depend on each strategy's
history requirements. Selected crypto defaults are RSI, Pin Bars, RSI + PB and
daily SMA crosses. The deployed eligibility function accepted the new symbol on
all four frames and excluded previous members and pre-enrollment findings.
Configuration comparison to revision 68 verified all other settings unchanged.
Sources include bot_runtime.managed_config, config_history, scanner_status,
telegram_portfolio.read_config and eligible. No test alert or order was sent.

## Stock RSI daily watch includes Monday — deployed 2026-12-08

Last reviewed: 2026-12-08. The approved change removes the first-trading-session
exclusion from stock_rsi_watch.cycles. Every trading session, including Monday
and Tuesday after a Monday holiday, starts its daily watch three hours before
regular close and expires 15 minutes before the next trading session opens.
Weekly schedules, holidays, early closes, delayed feed, qualification, ready
frames, routing and delivery gates are unchanged. No historical replay is added;
an expired missed watch is not recovered. Source SHA-256:
a1c1e6ee0dfa89bb8a160e7ed4ea374590ef3978b6bf2e7188469a5bf1afb64e.
This calendar rule supersedes earlier descriptions excluding the first session.
Direct Linux source deployment; no GitHub push or Cloudflare change.
Verification: existing service active/running, zero automatic restarts, loopback
health HTTP 200; served scanner manifest ae115f8ed18b2317 matches source. Four
deployed-source schedule smoke checks passed. Hosted UI returned HTTP 403 to
the verification request; UI unchanged. See STOCK_RSI_MONDAY_DEPLOYMENT.json.

## Coverage repairs — reviewed 2026-12-07

SPX Colmex 1h resumes from a user-approved fresh baseline; the previous checkpoints
and pending records are archived in the coverage-code backup. Alerts in the
November 26–30 history gap are intentionally skipped; no catch-up replay was run.

Alpaca live intraday reads use only the complete candle suffix after a missing
bucket. They never bridge incomplete OHLC; recent incomplete buckets remain
ineligible. Explicit historical reads retain strict gap rejection. SPCX 4h now
has 242 complete recent candles; other strategy/rule identities are unchanged.

USOIL# daily uses the broker's native D1 bars (colmex-mt4 2.4.2), preserving short
holiday-session OHLC. UTC policy, live source identity, freshness and forming-bar
checks apply; missing weekdays reset the usable suffix and a missing latest day
fails closed. M1/M5/H1 exports and all Forex feeds are retained. Native oil history
currently provides 175 validated daily candles: RSI and pin bars have enough,
while SMA 50/200 still requires 201. No price interpolation or test alerts/orders.

## MU live feed repair — reviewed 2026-12-07

MU monthly, weekly, daily and 4h now use verified Alpaca SIP split-adjusted
US-equity bars instead of absent CSV files. Existing strategies and timeframes
are retained. The new source establishes a baseline through normal scanner
processing; no historical catch-up or test Telegram delivery is requested.
Intraday candles retain the existing RTH aggregation and delayed-feed policy.

<!-- BEGIN SHARED STRATEGY ENGINE -->
## Shared strategy package — reviewed 2026-12-07

The Linux detectors delegate to `family_strategies` (release 1.0.0), whose canonical
source is `mac-kraken-companion/strategy-engine`. The Mac finder runs the same
package against public Kraken candles. Linux keeps its existing scanner scheduling,
persistence, lifecycle events, preferences, deduplication and Telegram routing.
The extraction preserves the deployed rule parameters and identities, including
RSI period 3 and RSI+PB opposite-wick, immediate-next-candle qualification.
No delivery history, cursor or database schema is reset by this migration.

Future engine releases must update both consumers using the same release manifest;
rule identities include the engine revision after this baseline release. Editing
the old delegated function locations does not change strategy behavior. Alert-rule
changes must still be described here. A staged migration is not proof of production
activation: verify the installed `strategy-release.json`, running service start times
and scanner progress after activation.
<!-- END SHARED STRATEGY ENGINE -->

<!-- BEGIN STOCK RSI 4H VALIDATION -->
## Stock RSI watch: 4h validates the higher setup; entries use 15m/30m/1h

Last reviewed **2026-12-06** against `stock_rsi_watch.py` (`READY_FRAMES`,
`lower_observation`, `emit`, `normalize_ready_roles`) and `stock_rsi_runtime.py`
(`update_tracking`, `tick`, `flush`). This rule supersedes earlier stock-watch
text treating 4h as an entry-ready timeframe. It applies only to the dedicated
stock RSI watch, not other stock/crypto RSI strategies or periodic reports.

- Only **15m, 30m and 1h** produce lower-reached and setup-ready events. Each
  retains the same-direction divergence, exact-pair close recheck and existing
  data timing, delivery dependency and entry limits.
- **4h is supporting validation of the existing daily/weekly parent**, not a
  mandatory prerequisite for the three entry timeframes. Its forming match is
  tracked silently; its exact pair must survive the completed 4h candle to enter
  `validated` state. It emits neither lower-reached nor setup-ready alerts and
  never consumes the five-ready-stock quota. An invalid 4h candidate cannot
  validate or independently invalidate the higher parent. Parent invalidation
  still cancels pending matches. Missing data never implies failed validation.
- Validation stays attached to its parent and never becomes a new parent.
  Process 4h context before entry timeframes at the same data cutoff. New ready
  messages record whether a completed 4h validation was known when generated;
  an earlier ready message is not retroactively upgraded or resent.
- On loading each persisted cycle, the idempotent role upgrade converts legacy
  4h `ready` matches to `validated` and rebuilds counts from 15m/30m/1h ready
  matches, retaining valid entry counts even after later parent invalidation.
  Existing sent events remain historical evidence. Pending legacy 4h lower/ready
  events are marked `validation-only` without sending; unsupported ready frames
  are also blocked. No history, delivery ledger or baseline is reset.
- Existing watch sessions, delayed SIP feed, schedules, higher-parent rules,
  destinations and ordinary scanners are unchanged. No schema migration is
  required. Tests cover both directions, all entry frames, restart migration,
  old outbox suppression, quotas and failed or invalidated validation. Production
  verification is recorded separately in `STOCK_RSI_4H_VALIDATION_DEPLOYMENT.json`.
<!-- END STOCK RSI 4H VALIDATION -->

# Telegram alert logic — canonical reference

## Current Portfolio replacement — verified production (2026-12-06)

Last reviewed: 2026-12-06. The user's complete replacement list is NDAQ, MSI,
HD, ALK and AMAT. PostgreSQL `trading_runtime` managed configuration revision 57
is fully applied by the existing worker. CRWV and AUR are removed only from this
group; their global scanning and other destinations remain unchanged. The group
remains Current Portfolio, -5276778238, enabled for all qualifying enabled
strategies on 4h, daily, weekly and monthly (SMA crosses remain daily).

Alpaca read-only asset lookups verified NASDAQ:NDAQ (Nasdaq, Inc. Common Stock)
and NYSE:MSI (Motorola Solutions, Inc.) as active US equities; both returned five
recent daily candles. They were added using the existing HD stock defaults:
Alpaca, monthly/weekly/daily/4h, RSI, Pin Bars, RSI + PB and daily SMA crosses.
Existing assets/settings were compared unchanged apart from these additions and
the portfolio replacement. HD retains enrollment 1796026863.280012; ALK and AMAT
retain 1795507958.6499248. NDAQ and MSI start at 1796552690.8960028, excluding
pre-enrollment findings. The exact `asset_enrolled_at` map contains only the five
current members. Position direction and quantity are not filters.

Read-only PostgreSQL-backed smoke verification accepted all 20 current
symbol/frame combinations and rejected removed symbols, lower frames and old
NDAQ/MSI findings, with Telegram delivery mocked. The active worker reports all
eight NDAQ/MSI coverage entries, awaiting the December 7 US equity opening at
14:30 UTC. This confirms enrollment and routing, not a natural alert delivery.
No source code, schema, deployment, service restart, additional scanner, test
alert or order was needed. No GitHub push occurred. Sources: production
`managed_config`, `config_history` revisions 56/57, `scanner_status`,
`telegram_portfolio.read_config`, `eligible`, `deliver_portfolio`, and Alpaca
read-only asset/candle responses. Earlier portfolio membership records below
are historical and superseded by this list.

## NEAR Kraken perpetual feed — verified deployed 2026-11-30

Verified production switch: the canonical asset `NEARUSD` uses Kraken
multi-collateral perpetual contract `PF_NEARUSD`, trade-price candles from
`https://futures.kraken.com/api/charts/v1/trade/PF_NEARUSD/{resolution}`.
Source identity is `kraken:Kraken:PF_NEARUSD`, distinct from the historical
`kraken:Kraken:NEAR/USD` spot feed and the former Binance monthly source.
`near_futures_cutover.configure` preserves strategy/timeframe selections, market
classification, portfolio membership and notification preferences; it removes
mixed-provider overrides and sets the chart mapping `KRAKEN:NEARUSD.PM`.

`kraken_feed.fetch_kraken` dispatches only this exact contract to
`kraken_futures.fetch`. Other Kraken symbols retain their existing spot path.
Native futures intervals use provider opening timestamps and their interval end;
only candles ending at or before the request start qualify. Weekly candles retain
the native Kraken futures weekly anchor. Monthly candles aggregate complete UTC
calendar months from daily futures candles; partial inception/current months are
excluded and missing days within a full month fail closed. There is no spot,
mark-price, index-price, or alternate-venue fallback. Invalid OHLC, duplicate
starts, invalid volumes and malformed timestamps are rejected.

The existing NEAR RSI(14) 5m profile, ATR exception, demand controls, higher-frame
context, regular/hidden divergence rules and routing continue for the futures
symbol (`rsi_profiles`, `near_alerts`, `rsi_context`). Other frames retain RSI(3).
`alert_display` identifies `NEAR/USD Perpetual` and the Kraken Futures
multi-collateral provider. The shared snapshot cache separates exact symbols;
scan-state, candle-cache and context keys keep historical spot data separate.
The first futures scan establishes its own baseline and does not replay old alerts.

After publication approval, with the existing scanner stopped,
`near_futures_cutover.apply` checks the expected configuration revision and applies
one transaction: change NEAR, cancel old-feed pending RSI and strategy messages,
and cancel old RSI+PB waits through the existing configuration-change handler.
Sent receipts and historical findings/candles remain. No test alerts or orders are
sent, and no additional scanner starts. `cloud/kraken-futures.sql` extends the
existing Linux PostgreSQL provider validator for the exact perpetual symbol and
its monthly aggregation, preserving authorization and function grants. No new
tables or Cloudflare UI publication are required; the JavaScript replay profile
is updated for parity.

Read-only public-feed checks verified all eight configured timeframes. As of
2026-11-30, 52 complete monthly futures candles are available, below the unchanged
64-candle RSI minimum; monthly RSI must report insufficient history. Native weekly
candles currently end Thursday 00:00 UTC; weekly equivalence to a TradingView
calendar-week aggregation has not been verified. The screenshot's 15m futures
candles were verified: 10:00–10:15 Israel, O 2.991 / C 2.9794; 10:15–10:30,
O 2.9794 / C 2.9822. These differ from the old spot alert's candles.



Verified rollout at 12:16 Israel time: commit
`bcbd32ffa1bcb81167489f0b13ff835eb0edee86`, branch
`codex/near-kraken-perpetual`, configuration revision 53 and scanner fingerprint
`b9c3dc7df88db4bb` (UI unchanged). Seven frames established futures baselines;
subsequent 5m/15m futures candles were processed by the existing worker. Monthly
RSI reports 52/64 candles. Exact file hashes, served manifest, both service health
checks, one worker owner, database validator and API 401 boundary passed.
[Linux/Windows builds and frozen-app smoke tests](https://github.com/idodidodi/trading-bot/actions/runs/46396163093),
[desktop checks](https://github.com/idodidodi/trading-bot/actions/runs/46396163100)
and [external Cloudflare build](https://github.com/idodidodi/trading-bot/runs/141771282103)
passed for that exact SHA. Legacy executable publication stayed skipped; no
Cloudflare production UI publication or test alerts/orders occurred.
Production `NEAR_FUTURES_DEPLOYMENT.json` records the backup and verification.
This paragraph records post-publication verification, not another code release.

## Current Portfolio replacement — verified deployed (2026-11-30)

Last reviewed for this change: 2026-11-30. The user's replacement screenshot lists
HD, CRWV, ALK, AMAT and AUR. The activated replacement removes NVDA and ANT from
this group's delivery only. Side, quantity and average fill are not routing
filters; both bullish and bearish qualifying alerts remain eligible. All enabled
strategies retain 4h, daily, weekly and monthly routing (SMA crosses remain daily).

Read-only production checks found managed revision 51 fully applied on local
PostgreSQL `trading_runtime` at 127.0.0.1. HD was absent from configured assets and
scanner coverage. Alpaca's asset endpoint identified active US equity NYSE:HD,
Home Depot, Inc. Activation enrolled HD using the existing AUR stock defaults
(RSI, Pin Bars, RSI + PB, daily SMA crosses), preserving every existing asset and
its settings. ALK retains its existing RSI, Pin Bars and SMA-cross choices.

The deployed `telegram_portfolio.read_config` now reads `managed_config.payload` key
`telegram_portfolio`, with no file fallback; an absent setting disables portfolio
copies. The setting was written in the same transaction as HD's asset addition before
replacing the reader. The old JSON file was retired into the deployment backup
and is no longer an authority. The group remains -5276778238. Retained CRWV/ALK/AMAT/AUR keep their
original enrollment timestamp; HD received an `asset_enrolled_at` value at
activation, excluding pre-enrollment findings. Replacement is not append.

Eight targeted tests passed without production writes or network delivery,
covering PostgreSQL authority/missing settings, this exact replacement, retained
and new enrollment, exact frames, all supported notification metadata, and retry
isolation/worker ownership. Production revision 52 was applied by the existing worker after its restart at
10:21 Israel time on November 30. HD appears in coverage for all four frames,
waiting for the US equity session opening at 14:30 UTC. Comparing revisions 51
and 52 after removing HD and the new portfolio key proved all existing settings
unchanged. All four retained symbols preserve enrollment 1795507958.6499248;
HD enrollment is 1796026863.280012. A PostgreSQL-backed read-only smoke test
accepted 20 symbol/frame combinations and rejected NVDA, ANT, lower frames and
old HD findings with delivery mocked. Deployed module hashes and service health
matched the manifest. The original seven tests also passed against the production Python
environment. No test alerts or orders were sent; no natural delivery for this
replacement has yet been observed. Source commit and deployed hashes are recorded
in `PORTFOLIO_DEPLOYMENT.json`; backup is
`/home/ido/portfolio-refresh-20261130/backup`.
Sources: `telegram_portfolio.py`, `test_telegram_portfolio.py`, production
`managed_config`, `scanner_status`, deployed `telegram_portfolio.py`, and Alpaca's
read-only `/v2/assets/HD` response. The November 24 record below is historical.

Full-suite CI additionally exposed two non-signal routing tests that had no
portfolio database fixture. The reader now rejects reports, demos and other
non-signal events before accessing PostgreSQL, preserving their independent
routing. The added no-database regression test and both existing shared/demo
routing tests pass locally; the repaired SHA requires fresh CI verification.

## Current Portfolio — verified activated (2026-11-24)

Read-only Telegram API verification confirmed the user-supplied Current Portfolio
group is `-5276778238`, with `idodiTradingBot` an administrator. Production managed
configuration revision 51 is fully applied and enables CRWV, ALK, NVDA, ANT, AMAT
and AUR on 4h, daily, weekly and monthly. All six enable RSI, Pin Bars and daily
SMA crosses; all except ALK also enable RSI + PB. This change does not enable
additional strategies or alter scan qualification. ANT remains subject to limited
history following its recent enrollment.

The local `telegram_portfolio.py` delivery hook adds copies to this group for
those exact six canonical IDs and the four listed frames. Notification metadata
is read from the relevant signal table; RSI uses its structured payload. Existing
market and personal routing remains in place. Reports, demos, unknown notification
types, other assets and lower timeframes are excluded. The example configuration
is disabled: activation requires `telegram-portfolio.json` beside the runtime
modules, enabled with a positive enrollment timestamp. Findings whose confirmation
predates enrollment cannot be copied, including old queued findings. Membership
is the latest user-supplied list, not every asset marked portfolio. Sunday updates
replace the list; retained assets preserve enrollment and new assets receive a new
`asset_enrolled_at` timestamp. Removed symbols stop receiving copies. No reply
leaves the current list unchanged. The reminder is scheduled for Sundays at 09:00
Asia/Jerusalem.

Copies reuse `telegram_delivery.deliver` with the original event identity and
separate chat destination for durable deduplication and retries, existing sound
settings and shared dismissal behavior. A portfolio delivery RuntimeError leaves
the event retryable after attempting existing groups. Worker ownership and
retryable database exceptions propagate. No fallback sends portfolio-only copies
to another destination. A portfolio send may succeed before another destination
fails; the normal ledger prevents sending its copy twice on retry. Trend-pin-bar
copies, if such a strategy is enabled in future, reject retired reversal findings.

Verification: five local and staged-production unit tests cover exact assets/frames, enrollment,
notification strategy metadata, report/demo exclusion, independent shared delivery
on portfolio failure and worker ownership propagation. Telegram membership and
managed configuration were inspected without sending alerts or starting a scanner.
Publication was authorized and the existing Linux worker was updated at 10:12
Israel time on November 24. `PORTFOLIO_DEPLOYMENT.json` records the source commit,
base routing hash, deployed hashes and backup. Both deployed file hashes matched;
the worker is active and managed revision 51 remains fully applied. A live-config
smoke test using mocked delivery accepted all 24 symbol/frame combinations and
rejected lower frames, other symbols and pre-enrollment findings without writes,
alerts or orders. Five tests passed against the staged production module. The
production routing retains its existing fixes; `scripts/patch-portfolio-routing.py`
applies only this hook. Natural portfolio delivery has not yet been observed;
GitHub checks are verified separately against the final pushed SHA.
Sources: `telegram_portfolio.py`, `telegram_routing.py`
(`deliver_routed`), `telegram-portfolio.example.json`, `test_telegram_portfolio.py`.

## Configuration read freshness

`managed_assets.get` checks both one-time migration flags and the current configuration content hash on every call. Unchanged payloads reuse a process-local parsed copy, while revisions and applied revisions are always read freshly. Changes to payload content are fetched immediately even if an external writer leaves the revision unchanged. Returned configurations are independent copies. Database failures propagate; there is no time-based cache or stale fallback. The migration lock/recheck, explicit strategy opt-outs, worker ownership and effect checks remain authoritative. Sources: `managed_assets.get`, `managed_assets.migrate_rsi_pb`, `managed_assets.migrate_ma_cross`, `postgres_store.assert_worker`.

## Qualification and timing

- RSI findings are validated against the Markdown-derived rules, including close-based divergence, inclusive RSI tolerance, pivot spacing and second-pivot Bollinger-band wick touch. A provisional divergence is available at the pivot candle close. Structural confirmation after the configured right candles remains a finding but does not send another Telegram alert. Legacy clock-review slots are cancelled. Multiple first-pivot references share the logical second-pivot alert identity. Sources: `platform_app.py:83` (`validate_signal`), `platform_app.py:166` (`Store.insert`), `platform_app.py:214` (`signal_alert_identity`), `scanner.py:144` (`detect`), `platform_app.py:327` (`delivery_worker`).
- Scanner baselines, selected-universe start times, continuous-feed gaps and provider freshness gates remain in `scanner.scan_once`. First runs establish a baseline rather than flood Telegram with history. Catch-up findings are summarized, not sent as new signal alerts. No new API subscriber, replay or acknowledgment resets any baseline or queues a Telegram message.
- Pin-Bars and BB Pin-Bars use independently versioned closed-candle rules and the existing selection/baseline cutoff. A newly persisted eligible signal enqueues its existing notification only outside catch-up. BB Pin-Bars share the Pin-Bars routing category. Sources: `pin_bars.py`, `bb_pin_bars.py`, `candle_strategy.py:12` (`scan`).
- RSI + PB holds a versioned pending RSI setup and evaluates only its next expected candle, with market/session-aware scheduling. It does not substitute a later candle. Qualification, opposite-wick shape, direction, stale-data protection and missing-next-candle handling remain in `rsi_pb.py:28`, `:37`, `:82`, `:95`, and `:131`. Only new qualifying non-catch-up findings enqueue `rsi-pb:<id>` notifications. Source message rendering: `rsi_pb.message`.
- Daily momentum detection remains available in the dashboard and signal API. This change does not introduce a new momentum Telegram route or emit simulated trade outcomes from the signal service.
- `quiet_hours` is 23:30–06:30 Asia/Jerusalem, with timezone/DST conversion. Existing callers decide when to use silent delivery; the separation does not broaden that policy. Source: `platform_app.py:271` and `send_telegram`.

## Daily SMA crosses (Golden / Death cross)

- Strategy `ma-cross`: close-based SMA50 and SMA200, evaluated only on completed **daily** candles. Golden/bullish: previous SMA50 ≤ SMA200 and current SMA50 > SMA200. Death/bearish: previous SMA50 ≥ SMA200 and current SMA50 < SMA200. Equality on the current candle does not trigger. Invalid averages do not qualify.
- Require 201 valid closed candles to compare consecutive averages. No price-position, volume, or slope filter. A signal reports both averages, close, source and daily close time; it does not place an order.
- Enable once for all configured assets, including disabled assets without enabling the assets themselves; preserve subsequent strategy opt-outs. New and dynamically selected assets default to this strategy. All existing asset exclusions, market-hours/calendar rules, stock minimum price, provider validation and feed eligibility remain effective.
- Daily scanning is independent of the asset's other strategy timeframes: append a daily check when needed, running only `ma-cross` on that additional timeframe. Do not turn on other strategies for daily or run crosses on intraday/weekly/monthly bars. Missing daily feeds or fewer than 201 candles are reported as unavailable/insufficient history.
- The first eligible scan establishes a baseline without historical alerts. Subsequent cross events use the shared closed-candle strategy persistence and durable queue. Repeated scans/restarts do not enqueue an already recorded event. Catch-up findings are retained without individual Telegram notifications. Persistent below/above status is not a repeating alert; another qualifying crossing can alert.
- Queue prefix `ma-cross:`; independent `ma_cross_state` and `ma_cross_signals`. All markets use the single `other-signals` route (UI label **Other Signals**), separate from the `other.*` market categories. An empty/unavailable destination retries instead of falling back to General. Existing delivery deduplication, sound slots, retries and dismissal behavior apply.
- Personal copies require an explicitly registered `other-signals` personal route and honor that user's preference. Adding the shared destination does not automatically register personal destinations.
- `cloud/ma-cross.sql` upgrades hosted validation, route preferences, daily signal API, runtime tables and existing asset defaults. Apply before the matching worker/UI deployment. The installation's destination is held in routing settings, never hardcoded in application source.
- Local verification on 2026-11-06: Telegram `getChat` confirmed the exported **Other Signals** group identity, and a read-only check found no existing reference in the live shared routes and one personal-route reference. The prepared routing update clears that old personal assignment while retaining unrelated settings. After integrating the current production signal service, 130 targeted backend tests passed in disposable Postgres; all 41 UI tests and the static dashboard build passed. The complete backend suite passed: 545 tests, with one environment-dependent skip; this includes feed activation history requirements. No test messages were sent. These implementation/configuration changes are not yet published to production.

New crossover events also flow through the existing signal API, with SMA evidence; no execution behavior is added.

Sources: `ma_cross.py`, `scanner.py` (`scan_once`), `candle_strategy.py`, `managed_assets.py` (`ensure`, `migrate_ma_cross`), `market_feeds.py` (`verify`), `telegram_routing.py`, `telegram_personal.py`, `cloud/ma-cross.sql`, `scripts/configure-other-signals.py`, `web/app.js`.

## Routing and delivery

For existing market-specific strategies, `telegram_routing.select` chooses the market/strategy route with configured General fallback. Daily SMA crosses use the dedicated `other-signals` route and never fall back to General. It durably remembers destination choice per logical event. Unknown legacy market metadata is recovered using the existing stored evidence. `deliver_routed` can use General fallback for a destination-specific error; it does not reroute ordinary transient failures arbitrarily. Sources: `telegram_routing.py:37`, `:43`, `:48`, `:64`, `:92`.

Personal delivery uses registered recipients and existing opt-in category preferences/routes. Personal failures do not stop other recipients; per-destination dedup supports retry. Group dismissal and personal owner-bound dismissal retain their respective behavior. Sources: `telegram_personal.py:15`, `:22`, `telegram_checklist.py:12`, `:16`, `telegram_dismissal.py`.

The existing `delivery_worker` first claims pending notification work, then RSI findings, respecting retry deadlines and `migration_holds`. Claims use `FOR UPDATE SKIP LOCKED` with a 90-second reservation; failed RSI attempts retain sanitized errors and capped backoff. An empty queue waits one second. Dry-run work is recorded as dry-run and is not automatically resent on later enablement. The shared database effect gate and installation owner still protect external sends. Sources: `platform_app.py:327`, `telegram_delivery.py:36`, `postgres_store.assert_worker`, `local_settings.delivery_dry_run`.

Telegram delivery is not exactly once after an ambiguous network failure. Preserve sender identity, logical event IDs, delivery journal, message IDs, leases and pending holds during deployment. API cursor acknowledgments are unrelated to Telegram acknowledgment/dismissal. Do not bulk replay alerts to test a migration.

## Execution separation and Telegram handoff

The service no longer starts `paper_worker` or imports broker executors. Broker ownership, accounts, policy and execution data are in the separate `idodidodi/trading-executor` repository. All ordinary detection-alert paths described above remain in this service.

Bybit's opposing-divergence close notice still uses the exact `demo_exit` renderer in `chasing_runtime.text_for`, the `live_positions` opt-in route, the original per-trade/per-user identity and original event timestamp. It says a reduce-only close is queued and explicitly does not assert submission/fill confirmation. Execution now commits that fact to its own durable outbox before the broker write. The authenticated `/v1/execution-events` receiver validates it, deduplicates project/notice ID, and transactionally creates the existing signal-service chase session/outbox entries. Only subscriptions explicitly granted execution-notice permission can call it. Recipient lookup, rendering, retry, callback state and Telegram sends stay here. Sources: `signal_service.execution_notice`, `trading-executor:demo_execution.divergence_close`, `trading-executor:signal_client.Client.flush_notifications`.

An API outage can delay this broker-generated notice until the durable handoff succeeds. The runner retains a 15-second idle interval and flushes pending notices after execution processing. This additional network boundary means identical wall-clock latency cannot be guaranteed; event time/message/routing are preserved. Neither handoff nor a Telegram message proves a broker fill.

The sole scanner also publishes opposing RSI evidence for PB-only consumers from its existing candle data. This adds API evidence only, not a Telegram route or a second scanner. New signal-contract `updated`/`invalidated` pivot lifecycle events never enqueue, retract or resend Telegram alerts. Consumer registration/backfill/replay is independent of existing alert state.

## Verification

Regression coverage includes `test_telegram.py`, `test_telegram_routing.py`, `test_telegram_personal.py`, `test_telegram_delivery.py`, `test_telegram_checklist.py`, `test_telegram_dismissal.py`, `test_signal_alert_grouping.py`, `test_chasing_runtime.py`, `test_crypto_auto_chase.py`, `test_position_monitor.py`, and the execution-notice handoff test in `test_signal_service.py`. Tests use disposable storage and mocked Telegram/broker responses. No production test messages or orders are part of verification.

## Chasing suspension

The owner requested cancellation of all chasing and use of its Telegram chats.
`chasing_runtime.CHASING_SUSPENDED` disables manual and automatic enrollment even
when an old `DIVERGENCE_CHASING_ENABLED=true` setting remains present. Signal
messages no longer attach Chase controls. Previously sent start, lookback and entry
buttons acknowledge suspension without changing state; authenticated exit reporting
for an existing position remains available.

The existing worker retires owner-owned, unentered `chasing` and `complete_first`
sessions as `expired`, clears their next deadline, cancels pending lookback and
increments their revision. It suppresses queued watch events. Telegram delivery
also gates the `chasing` and `crypto_auto_chase` routes, including rows loaded before
cancellation. No new cancellation messages are sent to those chats. Messages already
accepted by Telegram cannot be recalled by this suspension.

Demo execution rejects new `chase-4h-5m` intents. Existing submitted/open trades
continue reconciliation and exit management; RSI + PB execution remains separate.
The later Linux signals-only boundary below disables manually reported position monitoring in this service.
This change does not close positions or send test orders. Original RSI, Pin Bars
and RSI + PB signal routing and qualification are unaffected.

The dashboard shows suspension notices and offers no chase activation or chat
registration controls. The original controls remain as explicitly archived
functions; the strategy engines, historical sessions and route registrations are
retained for future reference. No Telegram groups or messages are deleted.

Reactivation requires a reviewed change to the suspension constant, an explicit
review of preferences, chat destinations and execution policy, and regression
checks. Previously cancelled sessions and suppressed alerts must not be replayed.

Sources: `chasing_runtime.py` (`enabled`, `cancel_unentered`, `tick`, `callback`,
`deliver_pending`, `worker`), `telegram_personal.py` (`deliver_personal`),
`idodidodi/trading-executor:demo_execution.py` (`intent`), `web/app.js` (`chasingControls`,
`cryptoAutoChaseControls`, archived controls).

## Production verification

The source suspension is included in the deployed `d53453c` baseline. Following explicit owner approval,
production runtime cancellation was verified on 2026-11-06: all 140 unentered
chases were retired (156 expired including previous history), zero active or
completed-unentered chases remained, manual and automatic chase preferences were
off, and the demo entry policy retained only RSI + PB. The 317 sent messages and
historical groups were retained. Live-position notification preferences remained
on; there were no open demo trade records at verification. No test alerts/orders
were sent and the existing worker was not stopped for this cancellation.

## Done/Undo dismissal and recovery


Personal alerts and shared alerts with group dismissal enabled use a server-side three-second grace period. Leaving a Telegram chat/folder does not cancel it. Pending deadlines survive worker restarts; dry-run pauses external effects. Personal callbacks require the enrolled user; shared-group callbacks require the matching message/chat.

After the grace period, Undo only acknowledges that the window ended; the listener handles deletion separately. Telegram's explicit `message can't be deleted` rejection (including its 48-hour deletion restriction) replaces the countdown with a completed/manual-delete notice and removes Undo. Already-missing messages count as deleted. Other API failures, including a failed fallback edit, keep the item pending with a persisted 30-second retry deadline. One failed item does not stop other pending deletions or callback polling. Database/ownership failures still propagate. Recovery applies to existing persisted pending messages when the updated worker runs; messages without recoverable database state are outside this repair. Production recovery has not been verified.

Sources: `telegram_dismissal.py`, `telegram_personal.py` (`process`, `next_deadline`), `telegram_checklist.py` (`api`, `_worker`); [Telegram deletion limits](https://core.telegram.org/bots/api#deletemessage).

## Colmex scanner integration

Published Colmex integration (deployed at revision `2e9c5aa`; the combined separation release still requires its own verification): `colmex_feed.py` connects the
scanner to the separate `colmex-mt4` package (`mt4/reader.py`). Colmex is a dedicated
primary provider with exact broker symbol identity, including `#`, and exchange
`Colmex-MT4`; no cross-provider fallback or assumed TradingView match is allowed.
The operator's 2026-11-06 UTC confirmation is recorded in `mt4/timezone-policy.json`.
Each read checks terminal/catalogue freshness, connection/configuration state, active
symbol and subscription revision, valid completed M1 OHLC, and live quote time.
Scanner integration supports 1h/4h/daily UTC aggregation. H4 starts at 00/04/08/12/16/20 UTC.
Only complete buckets in the most recent contiguous suffix are eligible. Missing
minutes or whole buckets reset that suffix; no market-break calendar is inferred.
The existing strategy minimum-history and first-scan baseline rules still apply.
Current SPX history only produced two eligible H4 bars in the read-only smoke test;
this does not meet strategy history requirements. Unknown gaps remain a readiness
blocker. Open-session unavailable Colmex reads retry in 30 seconds; the market-session gate below skips verified closed sessions and moves deadlines to reopening.

`cloud/colmex.sql` exposes authenticated `/api/colmex` requests to installation
members (including viewers), with owner identity taken from auth.uid(), per-user
revision checks, 10 requested exact broker-classified catalogue forex pairs per user, and a 50-symbol
shared collection capacity. Removal works offline. No arbitrary owner IDs or paths
are accepted. `colmex_runtime.py` reconciles active members' requests plus enabled
configured assets under one exporter owner named `scanner`, preserving the existing
portfolio and other exporter owners. A separate bridge thread in the existing worker
refreshes requests/status every 30 seconds, independent of long scans; it emits no
signals or alerts. The scanner takes the reconciled request set at each scan start.
Revoked members cease contributing demand;
an explicitly disabled configured Colmex symbol takes precedence over requests.
Requested pairs are scanned as shared 4H forex assets using RSI, Pin Bars and RSI+PB.
Existing alert routing and personal category preferences apply: requesting a pair
is not Telegram enrollment and does not make its alerts exclusive to the requester.
Removing a request stops its contribution, not other users' or portfolio demand.
No Telegram chat command is introduced; subscribers use the authenticated Assets UI.

Verified locally: exporter live reload; reader/time-mapping/gap tests; authenticated
Postgres ownership, revision, offline removal and capacity tests; synthetic scanner
baseline and signal persistence; UI request controls. Tests use disposable data,
not production signals or Telegram delivery. Deployment requires the SQL migration,
package and worker configuration, and the hosted UI together. No production asset
selection or alert route has been switched by this implementation.


## Linux signals-only boundary (2026-11-06 correction)

Position management belongs to the separate trading runtime. The Linux signal
entrypoint no longer starts `paper_trading.worker` (including Bybit demo execution,
reconciliation and exits) or `chasing_runtime.worker` (including position
monitoring and position notices). Their shutdown joins are removed too. The
implementation remains available for reference and a separate trading service.
Signal scanning, ordinary signal Telegram delivery, dismissal handling, market
summaries, backtests and the Colmex feed bridge remain in the signal service.

This supersedes the earlier statement that Linux should retain position management
and RSI + PB *execution*. RSI + PB signal detection and its signal alerts continue;
its demo order execution does not. On 2026-11-06, production demo execution was
disabled and position notification preferences were turned off. Manual and
automatic chasing remain off; there were no open demo trades or entered chase
positions. Alpaca paper execution was already disabled in the worker environment.
No orders were placed or closed by this correction. The boundary was published in `d53453c`; this combined separation release requires its own deployment verification.

Source: `platform_app.py` (`main` startup/shutdown), `idodidodi/trading-executor:paper_trading.py` (`worker`),
`idodidodi/trading-executor:demo_execution.py` (`_cycle`), `chasing_runtime.py` (`worker`). Do not restore
trading worker startup here when reactivating a separate trading service.

## Colmex native backfill

When `COLMEX_HISTORY_DIR` is configured, the three reviewed index symbols use
operator-imported, hash-checked Colmex H1/M5 archives plus current native H1/M5
and M1 exports. Archive imports discard the forming final row. Broker candles
retain their original timestamps; a shifted GER40 H1 candle is never relabelled
or split to fit a UTC boundary. Whole source intervals tile each UTC bucket.
Fresh native source revisions replace equal historical intervals. Native H1 is
authoritative when available; M5/M1 fill only intervals they actually cover.

Quote sessions were read from the live TGLColmex terminal on 2026-11-06: SPX
Mon–Thu 00:00–21:15, 21:30–22:00, 23:05–24:00 UTC, Friday without the final session;
GER40 weekdays 01:10–21:00 UTC; USDINDEX weekdays 01:00–22:00 UTC. Seasonal rules
use New York for SPX/USDINDEX and Berlin for GER40, corroborated by the native
archive across October/November transitions. These calendars distinguish regular
closed time only; holidays, outages and absent trading-session bars are not filled.
A missing open interval resets eligible history. Fully closed buckets are skipped;
partly open buckets retain exact UTC boundaries and only actual quoted OHLC.

Live identity, revision, freshness and UTC-policy checks still apply. New/unreviewed
symbols retain the strict M1 path. Existing minimum-history, first-scan baseline and
alert routing rules remain. Importing archives does not by itself select a provider,
activate an asset or emit historical/test alerts.

## Separation reconciliation

The Linux signal process does not start chase observation or position monitoring. Chasing stays suspended; production position-notice preferences remain off. Execution-fact API receipts retain the existing durable renderer and opt-in gates; only authenticated external executor facts may enter that delivery path. No position prices or broker states are polled by that path. Colmex native history backfill is governed by the separate rules above.

`signal_notice_delivery.worker` only delivers queued external `demo_exit` facts whose stored session is an external demo-exit receipt. It never invokes `chasing_runtime.tick` or its worker. Dry-run and missing-token settings disable this delivery worker, and existing recipient opt-ins and delivery ownership checks still apply. It does not drain legacy position-watch events.

## Discovery boundary — reviewed 2026-11-07

The optional authenticated discovery API (`signal_discovery.py`, routes in `signal_service.handler`) reads published signal events, scanner coverage, configuration and reviewed calendars. It never advances delivery cursors, changes scanner eligibility/baselines, invokes scanners, enqueues Telegram notifications or authorizes broker execution. Discovery session/freshness exclusions apply only to discovery results; they do not alter existing signal qualification or Telegram routing. Calendar/grant provisioning is manual and default-denied. Deploying discovery does not activate a scanner, change notification preferences or send test alerts.

NEAR/USD five-minute RSI subscriber events may include informational higher-timeframe cache context (see `SIGNAL_API.md`). This does not alter Telegram destinations; five-minute Telegram alerts are excluded as described below, independently of subscriber publication. Baseline cache fills and cache refreshes produce no alerts themselves. Enabling 5m in managed assets enables ordinary strategy processing; it is an explicit deployment step, not performed by a cache read.

### Personal notification preferences

`web/app.js` (`personalTelegramControls`) offers **Deliver silently** for each subscribed route/category and one personal **Quiet hours** control with enable, start, end and a read-only local timezone detected from the browser. Both the adjacent save button inside Quiet hours and the bottom save button save the same complete preferences; both show saving/errors/success and prevent overlapping saves. Saving persists the displayed browser timezone, including when the user saves from a different timezone; merely opening Settings does not change stored preferences. This matches existing subscription granularity (for example Crypto · RSI), not individual findings or tickers. Unsubscribed categories disable the silence checkbox but retain its saved value. Messages continue to arrive during quiet hours.

`cloud/telegram-notification-sound.sql` stores `silent` and `quiet_hours` in `public.telegram_alert_preferences`, keyed by installation and authenticated user. The API validates category booleans, HH:MM times and timezone names, rejects equal start/end when enabled, and uses the existing revision check and per-user transaction lock. Older clients that omit the new fields preserve saved sound settings. Defaults are no per-category silence and disabled quiet hours (22:00–07:00, UTC). Viewers may change only their own settings; the worker reads them through `bot_runtime.personal_recipients()`.

`telegram_personal.py` (`personal_silent`, `deliver_personal`) evaluates wall-clock time at each personal delivery attempt using the configured IANA timezone, including daylight-saving changes. Start is inclusive and end is exclusive; start later than end crosses midnight. Repeated DST hours use the same local-time rule. Final silence is incoming silence OR per-route silence OR active personal quiet hours. Missing settings retain existing behavior; invalid manually written enabled quiet hours fail silent rather than block delivery. Retry attempts reevaluate the current preferences/time; existing eligibility, suppression and destination deduplication are unchanged. These controls affect personal copies only, not shared groups or another recipient's copies.

`telegram_delivery.py` (`deliver`) passes silence to the sender and does not consume the per-destination sound slot for an already-silent message. `platform_app.py` (`send_telegram`) maps it to Telegram's `disable_notification`; no message is intentionally delayed or omitted by a sound preference. Telegram/client mute settings can still suppress sound when these preferences permit it.

Deployment prerequisite: apply `cloud/telegram-notification-sound.sql` after the existing dashboard/personal migrations and before publishing the UI/worker. It wraps the installed API without replacing other handlers and can be rerun. Local verification uses a disposable loopback Postgres database and mocked Telegram transport. Production activation requires verification of the migrated settings, source fingerprints and single worker owner for the deployed commit; local tests alone do not establish production state. The isolated preview uses the actual UI component with browser-local demo preferences.

## Five-minute Telegram exclusion — reviewed 2026-11-07

Five-minute (`5m`) signal alerts are suppressed before destination selection and delivery, for every market and strategy, including shared routes, General fallback, personal copies and queued retries. RSI uses its structured payload; EMA/BB Pin Bars, RSI + PB and SMA-cross notifications resolve their persisted signal payload. Missing queued strategy records delay delivery instead of sending without a timeframe check. Suppression is recorded by the existing worker queue status handling. Previously delivered messages are not removed. Reports, summaries and connection tests retain their existing behavior.

Market scanning, five-minute candle processing, stored findings, higher-timeframe context and signal subscriber publication remain unchanged. Existing 1h/4h/daily/weekly/monthly Telegram behavior is preserved; this is not a new 1h/4h-only policy. Commit `50633b8` enabled NEAR 5m processing without adding an independent Telegram filter; its parent already routed all qualifying timeframes. Read-only production inspection on 2026-11-07 found 11 NEAR 5m deliveries to the configured Crypto RSI destination over the preceding seven days, all on November 7, and no other 5m crypto deliveries. This correction is locally verified only until separately deployed.

Sources: `telegram_routing.py` (`signal_timeframe`, `deliver_routed`), `platform_app.py` (`delivery_worker`), `test_telegram_routing.py`.

## Optional Linux working cache

`local_cache.py`, `managed_assets.cache_candles`, and `tiingo_feed.request_json`
add an opt-in local working cache. Live detection still uses the provider candle
sequence and the existing closed-candle/freshness validation. Tiingo response
freshness stays five minutes, checked against Postgres time; future timestamps
are rejected. Shared request budgets, worker ownership, baselines, duplicate
identities, signal queues and external-effects gates remain in Postgres. Local
cache failures surface as errors; they do not authorize offline delivery. Candle
publication must succeed before the scan proceeds, as before. No alert threshold,
routing or timing rule is changed. This describes tested local code, not verified
production activation. See `docs/local-scanner-cache.md` for storage operations.

## Preserved production listener recovery

Reviewed 13 November 2026 against the existing Linux source before the local-cache
rollout. `telegram_checklist.api` normalizes direct socket resets, HTTP protocol
errors, incomplete response reads and invalid JSON into sanitized `RuntimeError`
messages. The existing listener retry loop can then resume polling; no callback,
delivery, routing or deduplication rule changes. This records and preserves the
already-deployed production fix that was missing from the recorded Git revision.
Regression coverage: `test_telegram_listener_reconnect.py` (transport/body errors
and retry-loop continuation).


## Market-session request eligibility (reviewed 2026-11-14)

Sources: `market_sessions.py` (`state`, `closed_row`, `classify_unavailable`),
`scanner.py` (`scan_once`), `scan_schedule.py` (`identity`, `next_due`, `provider_lag`),
`colmex_feed.py` (`fetch_colmex`). This section describes source behavior;
production verification requires matching the deployed commit and manifest.

The scanner resolves each timeframe's provider before choosing its calendar. Live
cycles recheck wall time for each asset so a long scan cannot reuse an earlier
open-session decision; logs retain `request_at` separately from the cycle watermark. A
verified closed session skips the provider read, cached scan result, strategy
calculation and signal insertion, including catch-up and the independent daily
MA scan. Coverage says `market closed`, with `next_open_at` and a UTC reopening
explanation. Schedule identity includes the calendar version and market; stale
saved errors cannot override the gate. Both success and retry deadlines move out
of closed sessions. At reopening normal reads resume immediately; unavailable
Colmex data retains its 30-second retry, with no indefinite startup grace or
relaxation of quote freshness. Direct Colmex adapter calls also enforce this gate.
The closing UTC candle can be processed at the next opening; no OHLC is fabricated
and strategy baselines/deduplication are not reset. The existing reader and native
history aggregation are unchanged, so insufficient/incomplete history remains a
separate blocker (especially USOIL's strict M1 path).

Exact `colmex` / `Colmex-MT4` mappings for the reviewed TGLColmex installation:

| Symbol | Calendar timezone | Regular local sessions |
| --- | --- | --- |
| `GER40#` | Europe/Berlin | Monday–Friday 02:10–22:00 |
| `SPX500#` | America/New_York | Sunday from 19:00; Monday–Thursday 00:00–16:15, 16:30–17:00, 18:05–24:00; Friday 00:00–16:15, 16:30–17:00 |
| `USDINDEX#` | America/New_York | Sunday from 20:00; Monday–Thursday 00:00–17:00 and 20:00–24:00; Friday 00:00–17:00 |
| `USOIL#` | Europe/Berlin | Monday–Thursday 02:00–24:00; Friday 02:00–22:00 |

The three index sessions use the terminal specifications recorded on November 6
and native-history seasonal evidence recorded in the exporter repository's
`docs/STATUS.md`. Read-only November 14 snapshots corroborated the repeated
November 9–13 breaks and last Friday quotes: GER40 20:59:59 UTC, SPX and USDINDEX
21:59:59 UTC, USOIL 20:59:58 UTC. Exporter 2.20 was connected with fresh snapshots
and no configuration error. USOIL's regular hours are corroborated by the
[Colmex Pro specification](https://www.colmexpro.com/wp-content/uploads/2023/12/Contract-Specifications-Colmex-Pro-Ltd-Dec-2023-CFDs.pdf)
and the observed week. USOIL's seasonal interpretation is not established: its
request calendar is limited to November 6, 2026 through March 28, 2027 01:00 UTC,
and becomes `unknown` when the next opening crosses that boundary. Reverify
before the next European DST change. That older publication is from a different Colmex entity;
it conflicts with current terminal SPX/USDINDEX breaks and is not used to override
them. A schedule match alone never establishes that a historical outage was healthy.

Dated exceptions come from [Colmex Israel's November 2026 client notice](https://www.colmex.co.il/wp-content/uploads/2026/11/Update_November_2026_Clients.pdf),
whose table uses Israel time. On November 26, SPX closes 20:00 Israel and has an
extra November 27 01:00–02:00 window; Friday closes 20:15. USDINDEX closes 20:15
both days. USOIL closes 20:30 Thursday and 22:00 Friday. GER40 remains normal.
The implementation converts these to exact UTC-date windows, including the SPX
midnight crossing. No other broker holiday is invented. New monthly notices or
unscheduled closures require review and a calendar-version update; unknown
holiday outages remain failures rather than being silently excused.

Existing forex classification retains the Sunday 17:00–Friday 17:00 New York
week; broker-specific intraday/holiday overrides for requested pairs are not
verified. US equities on Alpaca/NYSE/NASDAQ/AMEX/NYSE ARCA use the existing
`market_calendar.py` holiday/early-close rules and regular sessions, corroborated
against [NYSE's official calendar](https://www.nyse.com/trade/hours-calendars).
The existing 20-minute closing-data allowance is labelled separately and permits
final delayed bars, not extended-hours trading. Crypto remains 24/7. CSV history
is not a live request. Other provider/symbol mappings (including Tiingo gold and
non-US equities) remain explicitly `unknown`, with normal freshness validation
and retry behavior; they never inherit an index or US-equity calendar by name.
Independent stock reports/universe history jobs and MT4's subscribed recorder
are not paused by this scanner gate. Terminal heartbeat and subscription
reconciliation continue during closures, and bridge outages remain independently
visible in Colmex status. No exporter binary or package change is required.

Unavailable checks record calendar version, session state and failure classification
alongside the original reason. `scripts/audit-market-sessions.py` classifies exported
Market check JSON offline without database/provider access. It distinguishes a
closure-compatible stale quote from an open-session failure and from a terminal
or history failure occurring during a closure. It does not automatically convert
historical errors into successes. Read-only review of 10,123 retained checks from
November 7 06:30 to November 14 06:29 UTC found 7,963 closure-compatible stale
quotes, 1,930 open-session data failures and 11 other failures during closures.
These are repeated asset/timeframe checks, not counts of distinct outages. The
open failures include USOIL incomplete buckets and real intraday quote gaps;
those are deliberately not suppressed. Raw production logs remain outside Git.

Local verification: 149 targeted Python tests passed against a dedicated disposable
Postgres database, covering boundaries, DST, holidays, closed-session request blocking,
reopening, preserved open-session errors, provider routing and stock strategy fixtures.
Offline replay maps all nine current Colmex asset/timeframe failures to closed
sessions with distinct next-open times. This is not production deployment verification.

## Optional PostgreSQL working data (15 November 2026)

`working_postgres.py` and `local_cache.py` add a loopback-only PostgreSQL backend for provider-response caching, candle copies and publication acknowledgements. Existing cache TTL and 24-hour republishing remain. Configured local failures propagate; there is no silent hosted-history fallback. Local CSV replay reads the local store. Shared worker fencing, provider quota reservations, command ownership, finding identities, callbacks, delivery offsets and deduplication remain in Supabase. No new live alert is generated by seeding or replay. This describes prepared local code, not a verified production configuration.


## Custom Stocks periodic reports — verified deployed 2026-11-30

Deployment enabled after verification of source and configuration. Requires `stock_reports.enabled=true` and the new
`stock_reports.custom_stocks=true` flag in the existing managed configuration.
The flag defaults to false; activation preserves all other configuration keys.
`custom-report-stocks.txt` contains 180 unique US stock symbols merged from the two
user-supplied files, retaining only Ticker, Company_Name and Subsector. Forex,
crypto, indices, commodities and four overseas listings were removed per user
instructions. List deduplication does not modify signal/delivery deduplication.
Blank source metadata is shown as Unavailable; missing candles are coverage issues.
A read-only Alpaca active-equity lookup on 2026-11-30 matched 179 symbols; PSTG was
absent. PSTG is retained exactly as supplied, without substitution. This lookup
does not establish candle availability or sufficient history for all timeframes.

`custom_stock_reports.jobs` reuses the existing schedule without changing it:
- Daily RSI and standard Pin Bars: 20 minutes after each US trading-session close.
- Weekly/monthly RSI: Sunday 08:00 / first calendar day 08:00 Asia/Jerusalem, using
  the preceding completed week/month.
- Weekly/monthly standard Pin Bars: two hours before the last trading-session close
  of the week/month, with the existing frozen provisional snapshot and labeling.

Only `rsi` and `pin-bars` are included. Both directions have separate matching PDFs;
no-match and coverage PDFs remain explicit. RSI + PB and BB Pin Bars are excluded.
Detector rules, history requirements, feed, cutoffs, retry/expiry semantics,
Telegram routing and sound are unchanged. The existing Periodic Stocks Reports
group receives these additional documents.

New run IDs start `custom-stocks:` and filenames start `custom-stocks-`; titles say
Custom Stocks and the metadata column says Subsector. A stock/candle may appear
in both universes. Each run snapshots membership/revision and rules; retries reuse
that snapshot and saved PDFs. Existing S&P IDs, stored PDFs, delivery records and
memberships are not rewritten/replayed. The S&P membership fallback excludes
custom snapshots so the added universe cannot replace the S&P constituents.
Existing due jobs run first. No new scanner, live signal table, alert baseline,
portfolio enrollment or order is created by this report group.

Sources: `custom_stock_reports.membership/jobs/run_due`,
`stock_reports.run_due/process/artifacts`, `stock_report_pdf.render`,
`telegram_documents.deliver_document`, `test_custom_stock_reports.py`.


Deployment verification: source `e58da905c40bb787c93dbe8fd90d89965f94c152` on `codex/custom-stock-reports`, configuration revision 54 fully applied. Scanner fingerprint `07d0c139e7f53858`; UI unchanged. All exact-SHA builds and frozen smoke tests passed. The first monthly report checked 180 symbols and delivered 35 bullish / 1 bearish matches plus coverage notes (AGYS, EROC, NTSK, PSTG, RAL) to Periodic Stocks Reports, message IDs 6150–6152. All 12 prior runs and 78 saved PDFs remained byte-identical. `CUSTOM_STOCK_REPORTS_DEPLOYMENT.json` records source hashes, backups, CI links and verification limits.
