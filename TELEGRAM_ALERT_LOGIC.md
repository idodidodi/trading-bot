# Telegram alert logic — canonical reference

## Telegram swing captions — last reviewed 2026-12-29

Local candidate in `scripts/swing-display` against the installed fda94f4
baseline. The two active Wyckoff caption consumers on that baseline are
`trend_pin_bars.message` and `platform_app.message` for annotated RSI.
The following changes apply only after scanner cutover.

* In `near_alerts.annotation`, capture `classic_trend.snapshot` on the
  finding's own timeframe through confirmed_at for trend-pin-bars across
  assets and NEARUSD RSI (including hidden). Store it as `display_swing`
  outside the Signal Service evidence allowlist. Preserve Wyckoff analysis,
  standard Pin Bar classic_trend and existing 4h trend_votes unchanged.
* Both formatters use `near_alerts.swing_line` and the standard Pin Bar
  label helper. Require four ordered confirmed swings and a matching
  swing-2-v1 timestamp. Show Uptrend · HH/HL, Downtrend · LH/LL or Neutral.
  Insufficient evidence, absent or stale snapshots, or inconsistent
  directional pairs yield Unavailable. Unannotated RSI retains no line.
  Never infer a trend from the chart preview, Wyckoff or the score.
* No edits to historical cards or already formatted queue text. No
  changes to qualification, scoring, routes, aliases, controls or retries.
  No new indicator decision line. Standard Pin Bars and all other caption
  paths retain their existing formatting.

## Crypto follow-up repair — last reviewed 2026-12-28

Local candidate in `scripts/report-coverage` against scanner 4d93db5. Linux had the ATR rules but favorable group triggers lacked the source and timeframe required for volume recording. A failure rolled back that source’s watches. The private pause marker could remain after missing history returned.

* In `alert_followups.process`, preserve the exact source and 5m trigger for volume, alias, queue and track updates in one transaction. Suppress crypto triggers outside zero through ten minutes from the trigger close at queue and delivery checks. Record fetch and processing errors separately. No stale requeue.
* In `main_demo_followups.restore`, after ATR becomes available, check contiguous missed bars before clearing the missing-history pause. Retire watches already triggered or cancelled during the missed interval without publishing those historical events.
* Both paths retain `crypto_watch` Wilder ATR(14) on completed 5m bars frozen at parent close. A one-ATR adverse touch cancels first. A favorable 0.5% touch or same-side 5m RSI(3) divergence triggers once after the parent. Neither a wick break nor a structural RSI invalidation replaces this test. Preserve the original committed parent score and existing symbol and strategy eligibility.
* `crypto_reports.py` reads accepted delivery receipts and canonical aliases for separate statistics. It cannot change routing, retries, approvals, entries or delivery. No history reader replacement or new Telegram destinations.

## Readable signal IDs — last reviewed 2026-12-28

Local candidate in `scripts/signal-aliases`, built against the installed scanner
sources recorded in its manifest. The checked Linux baseline has the standard
Pin Bar swing caption from `eeea98b`. No readable-ID rollout is implied here.

* `signal_service.publish` and the dedicated outboxes for named candles, group
  and private follow-ups, stock watches, chase and STRK volume bind live signal
  identities in the producing transaction. `signal_aliases.py` maps C (crypto),
  S (stocks), F (forex) and O (other) plus the uppercase frame (daily 1D,
  weekly 1W, monthly 1MO) to a common PostgreSQL sequence, padded to at least
  six digits. Numbers may skip. Machine IDs, scores and delivery keys are unchanged.
* Each follow-up has its own ID using its parent frame. A combined 1h/4h
  occurrence uses 4H. Keep the actual child frame in the message and show
  all available parent IDs. Private demo watches use their own source identity.
  Older parents can lack an ID. No backfill, historical message edit or replay
  allocation. Non-signal reports, operational notices and trade status messages
  have no new IDs.
* `telegram_delivery.deliver` reads by event key on each reserved attempt.
  Shared, personal, portfolio, dedicated and fallback copies use that same key.
  Receipt details add signal_alias and parent_aliases only when available.
  `platform_app.send_telegram` formats the ID before calculating UTF-16
  entities. To fit 1,024 caption or 4,096 text units, remove a separator or
  optional original-alert URL first. For a full card, keep the content and show
  its ID in a copy button. The private chase formatter also uses this helper.
  Parent references remain in the database even when the card cannot fit them.
* `telegram_checklist`, `telegram_dismissal` and `brain_refresh` retain the
  ID on Done, Undo and late score edits. No new callback, feedback, destination,
  subscription, quiet-hour or retry rule. Legacy records without aliases use
  the existing presentation.

## Standard Pin Bar Telegram trend — last reviewed 2026-12-26

Historical baseline `9f0255a` printed the Wyckoff
annotation on standard cards. The incremental patch in
`scripts/brain-swing-caption/scanner/pin_bars.py.patch` changes only
`pin_bars.message` and its presentation helper for new standard alerts.
The standalone application in this checkout is separate.

* At queue creation, use the signal's saved `classic_trend` from
  `candle_strategy.scan`. Match `brain/numeric.py:frozen_stage` on method
  `swing-2-v1`, signal close time and allowed stage. Show Uptrend,
  Downtrend or Neutral. Append HH/HL or LH/LL only with matching high
  and low pairs. A missing, stale or invalid snapshot shows Unavailable.
  Never infer direction from the pin, the score or Wyckoff.
* Shared and personal text and photo cards use the same line. No reformatting
  of queued or delivered messages. Existing score refresh, feedback, dismissal,
  identity, scanning, storage and routing logic are unchanged.
* This patch does not add a trend to RSI, trend pullbacks or other strategies.
  Until the swing caption rollout above, NEAR RSI and trend pullbacks show Wyckoff through
  `platform_app.message` and `trend_pin_bars.message`. No indicator vote
  line is added.

## Kraken four-hour trend pin scores — last reviewed 2026-12-26

Installed on Linux as `9f0255a` over `0aec75e`. File hashes and worker cutover
verified on 2026-12-26. Source references are the four Linux files
in `scripts/brain-trend-4h/manifest.json`, staged by `scripts/brain-first/stage.py`.

* `scanner/candle_strategy.py` and `scanner/trend_votes.py` freeze the
  measurements only for Kraken `4h` trend pullbacks (`trend-pin-bars-v4`).
  The snapshot uses the contiguous history ending at the closed pin, minimum
  21 bars. Compare the 8- and 21-close simple averages, RSI(14) with 50 and
  +DI(14) with −DI(14). Smoothing starts at the first change with weight 1/14
  thereafter. Higher readings favor a long and lower readings a short.
  `scanner/signal_service.py` adds the measurements to the event after its
  identity and duplicate checks. Retries cannot revise the original evidence.
* On first live detection, `brain/numeric.py` applies
  `numeric-kraken-trend-4h-v1` to this subset. All three with the pin add
  one point up to 10 (currently 5 to 6). All three against cap the score
  at 3 (currently 5 to 3). A split, tie (including numerical equality within
  1e-12 relative tolerance), missing or invalid snapshot leaves the score alone.
  Evidence and starting score are retained in the decision policy. Updates,
  catch-up, duplicates and existing decisions receive no new rating.
* Classic swing scoring still applies to standard pin bars only. There is
  no change to trend direction, signal eligibility, Telegram subscriptions,
  queueing, deduplication, routing, follow-ups, preferences or retry policy.
  No change to execution eligibility. The current Linux candidate's
  `brain/companion_feed.py` and `companion/brain-entry.cjs` exclude
  `trend-pin-bars` as entry parents. Active service configuration has not
  been rechecked for this candidate.

## Brain delivery and crypto follow-ups — last reviewed 2026-12-25

Local candidate only. The Linux changes below refer to the hash-pinned modules
in `scripts/brain-first/manifest.json` and supersede older behavior only after
deployment. No new Telegram recipients or trade eligibility are introduced.

* `scanner/scanner.py` prioritizes the twelve private contracts, then crypto,
  with hourly and four-hour frames first where named-candle ordering permits.
  Stock reports and momentum run after the market and follow-up checks.
  Provider pacing, daily-only SMA crosses and the twelve exclusions below stay in force.
* `scanner/crypto_watch.py`, `alert_followups.py` and `main_demo_followups.py`
  freeze Wilder ATR(14) from up to 140 contiguous five-minute true ranges
  ending at the parent close. Missing history pauses the watch. After that close,
  a completed five-minute bar touching one ATR against the parent reference
  cancels a crypto RSI or pin-bar watch, including a bar touching both limits.
  This replaces adverse percentage and wick invalidation. A same-direction
  RSI(3) divergence or favorable 0.5% touch triggers once. Existing grouping
  and IDs remain. The private feed cannot send Telegram messages. Existing
  authorized groups retain their own routing and delivery receipts. Noncrypto
  follow-ups retain their earlier limits.
* `scanner/candle_strategy.py` and `classic_trend.py` save alternating swings
  confirmed by two closed bars on each side on the standard pin bar's frame.
  `brain/numeric.py` starts at 5. Rising highs and lows favor longs, falling
  highs and lows favor shorts. Aligned adds one and opposing subtracts one.
  A breached last protective swing, mixed, equal or insufficient structure
  is neutral. Opposing structure overrides RSI pairing and bonuses do not stack.
  See the standard Pin Bar caption update above. Existing decisions are never rescored.
  The idle poll is 0.5 seconds. A structural RSI pivot invalidation alone
  does not revoke the frozen parent score.
* `brain/companion_feed.py`, `entry_scores.py`, `companion_history.py` and
  `delivery.py` separate scored scanner observations from actionable signals.
  Pending decisions stay upstream. Existing thresholds, risk limits and
  Telegram delivery prerequisites still apply. The ten-minute entry clock
  starts at the triggering close or volume checkpoint. New STRK volume
  events in `scanner/strk_volume.py` expire after ten minutes. Existing
  five-minute expirations remain binding. The one-minute publication window,
  once-per-hour identity, Telegram destination and volume rules are unchanged.
* Linux Companion's `brain-feed.cjs`, `brain-entry.cjs`, `brain_entry.py`,
  demo, STRK and group feeds require an exact approval, receipt and recheck
  before one atomic use for an automated demo or paper entry. The explicit
  manual challenge test is separate. Linux `signals.cjs` blocks legacy
  automatic subscriptions and local detection. Historical rows, untriggered
  watches and observations cannot authorize entries.

## Kraken perpetuals in Companion — last reviewed 2026-12-21

Prepared for the existing Linux worker, pending production verification.
The version-checked Linux patches in `scripts/kraken-companion/` apply to
the deployed modules identified by `before.sha256`. The standalone build
does not apply those patches. `companion_scans.enroll` adds PF_…USD contracts
for ADA, BCH, DOT, ETH, ICP, ONDO, SUI, TAO, TIA, TRUMP, WLFI and XAUT,
leaving spot, VeloTrade, STRK and NEAR entries unchanged. Kraken trade
candles use 1h, 4h, daily and weekly. RSI, Pin Bars, BB Pin Bars, Trend
Pin Bars and RSI + PB use all four frames. SMA crosses use daily only.
The existing closed-bar, minimum-history, baseline and catch-up rules apply.

For these exact Kraken sources `platform_app.Store.insert` cancels pending
RSI delivery and skips routing and follow-up registration. `candle_strategy.scan`
and `rsi_pb.scan` persist and publish findings without creating notifications
or watches. This excludes shared, portfolio, subscription and personal copies.
`daily_market_report.targets` excludes these feeds from the Telegram digest.
`signal_service.publish` remains active. Companion's `signal-log.cjs` reads
the latest lifecycle state of each live finding from the last 30 days for
enabled companion_log_only assets. Scanner observations have no demo attempt
ID. Separate direct demo events and their rules are unchanged.

## NEAR/USD minimum scan interval — last reviewed 2026-12-19

In local source, `scanner.scan_once` skips NEARUSD (including NEAR/USD)
on 5m, 15m and 30m after assembling the frame list, before strategy planning
or fetching candles. This applies to normal and catch-up scans. Group and
personal requests cannot restore those scans. The existing 1h, 4h, daily,
weekly and monthly rules remain in effect. The scanner filter does not edit preferences,
prior demand records or shared alert queues.

Separately verified in production on 2026-12-19, the dedicated NEAR Telegram
group has empty RSI and trend Pin-Bar selections (revision 1) and its asset
subscription is disabled. This blocks all frames via `telegram_asset_subscriptions`
and `near_alerts.allows_destination`. Other groups retain their routes and
preferences. The scanner minimum applies globally to new NEAR signals.

Production configuration revision 69 still lists all three short intervals.
Verified on trading-linux after applying the filter from 54e6b98, scan coverage begins at 1h despite those saved selections.

## Periodic HTML reports and market data — last reviewed 2026-12-15

The dedicated Pages gateway and PDF digest were activated at 6c5d645.
The HTML release below supersedes the earlier PDF-first delivery description.
It is documented before deployment. The delivery schedule, consolidation window,
recipients, signal criteria, deduplication, coverage logic and Gmail TXT attachments
remain unchanged. This applies to every linked daily, weekly and monthly report
including provisional, S&P 500, Custom Stocks and coverage notes. Zero matches
remain unlinked, with no empty email. Earlier issued PDF links remain valid until
their own expiry. Historical messages and completed runs are not rewritten.

report_digest.dispatch builds the original PDF links, renders stock_report_html.pages
from the same frozen rows and stock_reports.coverage_issues, and saves HTML bytes
in stock_report_documents before upload. Both types are published and checked before
notification. Telegram and the email body link to the searchable HTML. Each HTML
page includes its original PDF link. Existing published batches without saved pages
retain PDF URLs on retry. The email attachment selection still requires a nonempty
strategy TXT. The two onboarding lines remain in report_digest.render until the
January 12 task comments them out. The separate all-markets example is not a
scheduled scan.

report_channels signs the file type, name, digest and expiry as part of the
request path and timestamp. The private R2 Worker in cloud/report-downloads
serves HTML inline with a restrictive content policy, and PDFs as attachments.
All share the existing 30-day bearer-link expiry and 90-day object retention.
The Pages gateway forwards requests and holds no signing key.

stock_report_data.market_caps preserves validated FMP data and queries TradingView
for remaining US listings in batches of up to 250. Accept only unambiguous matches
on supported US exchanges with USD trading and fundamental currency. Positive fund
assets are labeled AUM when capitalization is absent. Never substitute AUM for
company capitalization. Supplementary quotes are latest available at retrieval,
not historical candle values. If unavailable or invalid, show missing metadata
without excluding a signal. stock_report_pdf and stock_report_html share the
snapshot. The supplementary screener endpoint may change or be unavailable.

## Optional report gateway — reviewed 2026-12-15

The signing secret is installed on the family-periodic-reports Worker. Direct
access from the scanner currently resolves to an ISP block page. Consolidation
remains disabled pending successful live download verification. Proposed fallback
in cloud/report-gateway uses a separate Pages project at family-periodic-reports.pages.dev
with a DOWNLOADS service binding to the existing Worker. Only enable
REPORT_PAGES_GATEWAY=true in report_channels.py deployments after confirming
the project hostname. All downloads and uploads still require the original Worker
signature. Pages holds no signing key or R2 binding. Delivery rules are unchanged.

## Periodic digest delivery — last reviewed 2026-12-13

Linux modules installed with digest delivery disabled pending signed download verification. Private bucket and Worker provisioned December 13. This section supersedes attachment delivery
below only when PERIODIC_DIGEST_ENABLED=true. Existing detection, membership,
eligibility, duplicate handling and scheduling stay in stock_reports.py and
custom_stock_reports.py. The live files checked on December 12 still use separate
Telegram attachments. No intraday jobs are part of this pipeline.

stock_reports.run_due and process wake report_digest.py inside the owning scanner.
The worker saves PDF/TXT bytes as before, then queues each eligible run with its
expected peers. Group by exact scheduled instant across S&P and enabled Custom
Stocks including daily, weekly, monthly, and provisional pre-close jobs. Dispatch
as soon as complete. With missing peers, allow up to 30 minutes from first ready
(5-second polling margin, shortened to reserve a minute before expiry). Late peers
form another batch. The cap covers waiting for peers. Network delays, downtime and
retries can delay actual receipt. Outstanding peers and incomplete coverage are
identified separately. Unsent Telegram batches expire at the existing report
deadline. Already confirmed Telegram deliveries may finish email retries separately.

cloud/report-digests.sql creates a private queue. The worker checks ownership,
effects, dry run and managed report enablement. report_channels.py uploads and
checks PDF sizes through cloud/report-downloads/worker.mjs before publishing. Both PUT and HEAD identify the FamilyTradingBot client because the Cloudflare edge rejects the default Python client with error 1010.
Use the dedicated family-periodic-reports.idodidodi.workers.dev endpoint and a private R2 bucket with lifecycle.json set to 90 days. The Worker validates
SHA-256 on upload and requires HMAC authorization for each object and operation.
The signed download URLs are usable by anyone holding them for 30 days from batch
creation. No directory listing. Keep REPORT_SIGNING_KEY only in Worker secrets
and the Linux worker environment. Disable request URL logging and traces for
this endpoint because URLs convey access.

One HTML Telegram message per batch goes only to TELEGRAM_STOCK_REPORT_CHAT_ID
using the existing ledger and per-minute sound cap. No Telegram attachments.
Matching PDFs and coverage notes are linked, zero matches have no link and
unavailable data is labeled. The two temporary onboarding lines in render are
active until manually commented out on January 12, 2027. No template date switch.

Gmail SMTP over verified TLS uses LINUX_MAILER_APP_CODE from the worker environment
for idoayal449@gmail.com. One email to idodidodi@gmail.com and moayal@gmail.com
includes PDF links and original nonempty strategy TXT files. Coverage and empty
lists are excluded. Skip email if no eligible TXT. Preserve the unprefixed symbol
warning. Retry unfinished deliveries every five minutes, recording Telegram
success and accepted email recipients separately. Ambiguous remote acceptance
before local commit can still duplicate a delivery. Previously completed reports
are never replayed. Deploy the SQL, private storage and secrets before enabling
the flag. Switch only between report windows with no pending legacy deliveries.


## Periodic TXT companions and completed-month custom Pin Bars — reviewed 2026-12-02

Previous attachment behavior deployed at eccfe63. `stock_reports.artifacts` records
exact distinct tickers shown in each PDF table. `stock_report_watchlist.attachments`
adds a UTF-8 `.txt` with the identical basename immediately after every newly
created periodic PDF: S&P 500 and Custom Stocks, all timeframes and strategies,
bullish/bearish, coverage and no-match documents. Coverage TXT lists coverage
symbols, not qualified signals. A no-match TXT contains only a newline and its
caption explicitly identifies the empty list. No historical reports are replayed;
already-persisted ready documents remain unchanged.

TradingView imports use comma-separated exchange-prefixed symbols. The read-only
Alpaca US-equity asset directory supplies exchange metadata (NASDAQ/NYSE, ARCA and
AMEX mapped to TradingView AMEX, BATS); share classes use dots. Each run snapshots
this metadata before persisting attachments. If lookup fails or an exchange is
unsupported, retain that ticker without a prefix and explicitly warn in the TXT
caption to verify unprefixed symbols before import; never silently omit a ticker
or block the PDF because supplementary metadata is unavailable. This fallback is
not a verified TradingView import. Reference:
https://www.tradingview.com/support/solutions/43000487233-how-to-import-or-export-a-watchlist/

`stock_reports.process` persists both files in `stock_report_documents`; filename
ordering delivers PDF then matching TXT. Each uses its own existing durable
Telegram delivery identity and the same destination, strategy routing and sound
preferences. A failed TXT retries its saved bytes without resending the delivered
PDF. `telegram_documents.send_document` uses text/plain for TXT and application/pdf
for PDF. No signal detection, eligibility, signal deduplication or original report
schedules change.

`custom_stock_reports.jobs` additionally includes standard `pin-bars` in its
completed-month custom job: the 1st calendar day at 08:00 Asia/Jerusalem, evaluating
the previous completed month, both directions. Existing custom monthly pre-close
Pin Bars remain separate and provisional. Original S&P monthly strategies remain
unchanged. No one-off report is sent as part of verification.

The 259-symbol list-only deployment is verified at source
`4b39bf038bfb5e41ebfcc43bc7847e6982e7c2e9`, branch
`codex/custom-list-2026-12-02`: Linux manifest scanner `c890842cb09f8db7`,
one worker owner, both services active, report history and managed configuration
unchanged. Linux/Windows standalone builds and smoke tests, desktop builds, and
Cloudflare preview check passed; legacy executable publication remains disabled.
A new scheduled delivery with the 259-symbol list has not yet been observed.

## Custom list merge — reviewed 2026-12-02, production verified

This list-only update supersedes the original 180-symbol membership below.
Merge the user's 114 supplied tickers into the deployed 180-symbol list (34
overlaps, 260 distinct supplied symbols); do not replace the existing list.
The resulting list contains 259 unique US-listed equities/ETFs. Explicitly supplied
ETFs are retained. Existing company/subsector metadata is preserved; new company
names come from the provider, while unspecified subsectors remain blank.

Ordinary pre-market/after-hours eligibility is checked against the configured
Alpaca asset directory: active US equities with `tradable=true`. Alpaca documents
that all symbols supported during regular hours are supported in extended hours:
https://docs.alpaca.markets/us/docs/orders-at-alpaca (reviewed 2026-12-02).
This is an eligibility check, not a requirement for a trade every extended-hours
session. Do not filter on fractional eligibility, overnight flags, or recent volume.
`OST` is active but currently `tradable=false` and is excluded. This is a provider
restriction, not a claim that every venue has identical eligibility.

Two obsolete symbols retain the same issuer under verified current tickers:
`PSTG` becomes `P` (Everpure), and `SSSS` becomes `NSLR` (Neostellar Capital).
Both replacements are active/tradable in the provider lookup on 2026-12-02.
Sources: https://www.everpuredata.com/company/newsroom/press-releases/everpure-to-change-ticker-symbol.html
and https://www.sec.gov/Archives/edgar/data/1509470/000149315226054220/form424b2.htm.

This changes only `custom-report-stocks.txt` membership. It does not switch report
candles to extended-hours prices, alter the RSI/Pin Bars rules, change schedules,
change destinations or sound, or modify signal/delivery deduplication. Future custom
runs snapshot the new membership; already-created runs keep their saved membership
and PDFs. Existing S&P reports are unchanged. No replay is requested.

## Custom Stocks periodic reports — local addition, reviewed 2026-11-30

Not deployed. Requires `stock_reports.enabled=true` and the new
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

Reviewed **2026-11-30** for local daily standard Pin Bars, preserved every-session RSI and dedicated periodic routing; **2026-11-23** for local stock-report schedules, daily RSI PDFs and market-cap metadata (not deployed); **2026-11-23** for additive NEAR routing (local, not deployed); **2026-11-22** for the prepared trend-only pin-bar correction; **2026-11-21** for the locally prepared NEAR 5m RSI14 override (not deployed); **2026-11-20** for regular/hidden RSI and the explicit NEAR-only Telegram subscription (source and rollout requirements reviewed); **2026-11-19** for Pin-Bar candle photos and caption controls; **2026-11-19** for staged Clerk identity handling (local only, not deployed); **2026-11-18** for fresh configuration reads with conditional payload transfer (prepared locally, not deployed); **2026-11-15** for the opt-in local PostgreSQL working backend (verified deployed at `ebe79c1` on 2026-11-18); **2026-11-14** for market-session request eligibility; **2026-11-13** for optional local cache freshness/publication; **2026-11-07** for global five-minute Telegram exclusion and personal sound controls; other sections retain their stated review scope. This file is the single current alert-behavior reference. Historical strategy/deployment notes describe their releases; when they conflict, use the implementations cited here. Telegram delivery, credentials, recipient data and callback ownership remain in this service.

## S&P 500 PDF reports — local update, daily Pin Bars not deployed (2026-11-30)


Read-only production checks on 2026-11-30 confirmed stock reports enabled and the
existing dedicated destination `Periodic Stocks Reports` (`-5347004785`). At the
user's explicit request, report-only functions evaluated the latest completed
session, 2026-11-27, using refreshed membership (503 securities). Telegram accepted
RSI bullish/bearish PDFs (3/29 matches), standard Pin Bars bullish/bearish PDFs
(64/15 matches), and a coverage PDF: message IDs 6053–6057. SKYD and VYLR lacked
RSI history; all 503 had sufficient Pin Bars history. Limited warm-up and missing
market caps are disclosed. All 13 PDF pages were visually checked before sending.
This one-off used the installed detectors and explicit `send_document` destination,
with local send receipts and no automatic retry of ambiguous attempts; it did not
use the worker's durable delivery ledger or alter its daily-run state. No production
database writes, additional worker, service restart, source deployment or orders
were involved. Recurring daily Pin Bars still require approved deployment.

Sources: `stock_reports.schedules/period/new_run/evaluate/process/artifacts/eligible`,
`stock_report_data.fetch_batch/fetch_preclose/market_caps`, `stock_report_pdf.render`,
`telegram_documents.deliver_document`, and `cloud/stock-reports.sql`.

- When `stock_reports.enabled` is true, the independent full-constituent report scan
  runs without price preselection or portfolio exclusion. It writes report rows and
  PDF bytes only: it never creates live signals, orders, strategy baselines or pending
  RSI + PB setups. Permanent-asset alert behavior is unchanged.
- **Daily RSI divergence, RSI + PB and standard Pin Bars:** each US trading session, scheduled 20 minutes
  after the regular close to allow closing data to arrive. Only completed daily candles
  are evaluated. Each strategy/direction has its own matching PDF (up to six), with all
  matching stocks in that PDF. RSI remains enabled every session, including the first
  session of a week and Tuesday after a Monday holiday. Daily BB Pin Bars are excluded.
  Standard Pin Bars reuse `pin_bars.detect` and its unchanged EMA 8/21, wick and touch
  rules, including the bullish trend-filter override; no RSI condition is added.
  Existing saved runs retain their snapshotted strategies and documents; adding this
  strategy does not reopen or replay previously completed RSI reports. New daily runs
  include Pin Bars. Dedicated PDF routing in local `telegram_documents.deliver_document`
  now matches the already-deployed routing verified in production on 2026-11-30; no group migration is needed.
- **Weekly/monthly standalone Pin Bars and BB Pin Bars:** existing matching PDFs move
  to two hours before close on the last trading session of the week/month. Both bullish
  and bearish directions remain separate. The later Sunday/first-of-month run no longer
  includes these strategies. No additional after-close copy is created.
- **Weekly/monthly RSI divergence and RSI + PB:** retain Sunday 08:00 / first calendar
  day 08:00 Asia/Jerusalem, respectively, for the preceding completed week/month.
  RSI uses the existing `scanner.detect(..., provisional=True)` pivot-close stage:
  its input candle is closed, but later right-side pivot confirmation is not required.
  RSI + PB retains its existing immediate-next-candle qualification and direction rules.
  Daily RSI reports use these same detector semantics; “after close” is not a change
  to confirmed-pivot detection. No indicator parameters were changed.
- The existing `market_calendar` determines sessions, scheduled holidays, early closes,
  and New York DST. Unexpected exchange closures require a calendar update. Different
  timeframes due on the same date produce independent report sets. The worker revisits
  reports at most every five minutes when idle; scan/provider/Telegram latency means
  actual delivery follows the scheduled instant rather than guaranteeing an exact minute.
- Pre-close reports freeze their snapshot at the scheduled instant, not the retry time.
  They combine closed native historical candles with one partial current candle built
  from completed daily bars earlier in the period and regular-session one-minute bars
  through the snapshot. Missing earlier sessions or a last minute bar more than five
  minutes stale make the snapshot unavailable. Later trades are excluded even on retry.
  PDFs/captions say **Provisional**; the price column says **Latest price (USD)** and the
  time group says **Snapshot**, not final close. These signals can change before close.
- All matching PDF stock tables now include **Market cap (USD)**, formatted in M/B/T.
  FMP `market-capitalization-batch` uses the existing `FMP_API_KEY`; entitlement, rate
  limits, malformed values or absent credentials can leave cells **Unavailable**.
  Lookup is only for matching unique tickers, once per report run; the snapshot is
  persisted and reused across its PDFs/retries. PDF notes identify source, retrieval
  time and available provider dates. Values are latest available company market caps,
  not historical values at the signal candle. They never filter signals or change
  non-PDF alerts. Market-cap production access has not been verified for this update.
- Membership and company/sector metadata refresh together. On refresh failure, use the
  latest saved membership, then the dated repository universe; missing names/sectors are
  disclosed as unavailable. Target 250 history candles, with each strategy enforcing its
  own minimum. Limited warm-up is disclosed separately and does not invalidate an
  otherwise eligible signal. Newly listed stocks may have shorter history.
- Empty strategy/direction pairs with evaluated data share the existing no-matches PDF;
  missing/short history goes into coverage notes instead of being treated as no matches.
  Coverage may add another PDF beyond the four matching PDFs. A stock may qualify for
  both RSI strategies. PDF grouping still uses signal candle open/end timestamps.
- Runs freeze membership, feed, rules, strategy subset, period, cutoff and deadline.
  Checkpoints, ownership leases, persisted PDF bytes and existing Telegram reservations
  remain. Daily retries use the New York session identity and remain eligible until New
  York midnight, including after Israel midnight. Pre-close retries expire at that day's
  session close; legacy RSI runs expire at Israel midnight. Provider failures retry hourly
  when at least an hour remains, otherwise produce disclosed unavailable coverage.
  Expired unfinished runs become `missed`; no historical catch-up runs are created.
  Already saved legacy runs/PDFs keep their frozen contents and original identity.
- Routing, personal preferences, fallback to General, dry-run behavior and notification
  sound limits remain those of `telegram_documents`. BB Pin Bars uses the Pin Bars route;
  combined no-match/coverage documents use General. Delivery retains the existing
  at-least-once limitation after ambiguous network failures.

Deployment prerequisite: reapply `cloud/stock-reports.sql` as schema owner to allow
`daily` in the existing run table; it preserves historical rows/documents and permissions.
Local verification: 84 report, schedule, RSI, RSI + PB and Alpaca tests passed on the
production-based branch against disposable Postgres, with report-provider/Telegram calls
mocked. The upgrade was rerun over the old timeframe constraint and retained saved PDFs.
Single-page and 100-stock multipage PDF previews were rendered and visually inspected.
No production scanner was started and no test alerts/orders were sent.
This section describes local code only; it does not claim this release is running in production.


## Additive NEAR routing — prepared locally (2026-11-23)

This section supersedes the exclusive-routing and scan-demand behavior of the
November 21 release below. Production was inspected read-only on November 23 and
still has those exclusions; the correction here is not yet deployed.

The NEAR subscription is an additional destination. NEAR RSI follows the existing
shared crypto RSI route (General remains its fallback) and enabled personal RSI
routes, as well as the dedicated subscription. Trend pullback pin bars similarly
use shared/personal crypto pin-bar routes plus the dedicated subscription. Legacy
EMA/BB pin bars again reach eligible other groups, but remain excluded from the
dedicated NEAR group, whose pin-bar choice selects only trend pullbacks. Retired
reversal payloads remain suppressed before delivery to any destination.

The general 5m Telegram mute remains: only explicit subscriptions receive those
copies. Dedicated group selections and enrollment cutoffs apply only to that
destination, including when it also appears in a shared or personal route. Other
personal opt-outs, enrollment times and sound preferences remain effective.
Deduplication is by bot/destination plus event, so one event reaches each eligible
group once, including when multiple routes name the same group. A dedicated
subscription delivery failure leaves the event retryable but does not prevent
personal copies; accepted destinations are skipped on retry. Missing shared
configuration does not prevent NEAR subscription or personal delivery.

Other eligible shared/personal groups now count as scan consumers even when NEAR
checkboxes are off. Trend pullback scans can remain active for those groups on
supported configured frames; existing asset eligibility and higher-frame RSI
context dependencies still apply. A dedicated destination alone does not count
as broad demand when its box is off. Resumed strategies retain fresh cutoffs and
baseline behavior; this change does not reset queues or replay suppressed history.

Sources: `near_alerts.needed/plan/allows_destination`,
`telegram_routing.select/deliver_routed`, `telegram_personal.route_for/deliver_personal`,
`telegram_asset_subscriptions.deliver_subscriptions`, `telegram_delivery.deliver`,
`scan_schedule.identity`, `candle_strategy.scan`.
Verification: 82 targeted tests passed against disposable Postgres with mocked Telegram transport; regression tests
in `test_near_redundant_routing.py` cover independent copies, destination dedup,
opt-outs, retry isolation, scan demand, 5m exclusion and retired reversals.
No production settings, queue rows, messages or orders were changed.

## Trend-only pin-bar correction — prepared locally (2026-11-22)

This correction supersedes the reversal qualification described for the November 21
release below. `trend_pin_bars.load_rules/detect` version `trend-pin-bars-v4` only
emits trend-aligned pullback pins: bearish after a downward impulse and upward
pullback, bullish after an upward impulse and downward pullback. Existing wick,
five-candle impulse and 1–12 candle pullback criteria are unchanged. The standalone
countertrend reversal fallback is removed. The exact Kraken 4h bearish alert closing
22 November at 18:00 Israel is now rejected, as is its bullish mirror. The previously
accepted 19:00 reversal is also rejected under the user's corrected requirement;
04:30 remains accepted and 13:45 remains excluded. No future candles are used.

`telegram_asset_subscriptions.deliver_subscriptions` rejects queued new-pin-bar
payloads unless `setup` is `trend_pullback`, including retries from the retired
reversal rule. Existing delivered messages and stored history remain intact. The
version change establishes fresh strategy baselines without historical replay.
Settings now labels this strategy “Pin bars: trend pullback.” RSI, Wyckoff annotation,
selected timeframes and the exclusive NEAR destination are unchanged. This correction
has not yet been pushed or deployed; the production record below describes v3.

## NEAR notification controls — verified production (2026-11-21)

The owner-only Settings grid chooses RSI divergence and pin bars (trend pullback plus reversal)
independently on 5m, 15m, 30m, 1h, 4h, daily and weekly. The existing single NEAR
subscription remains the destination authority; no browser-supplied chat/user ID
is accepted. `cloud/near-group-preferences.sql` verifies installation ownership
and runtime identity, serializes saves and checks revisions. Empty selections
pause that category for this group. Group migrations cascade preferences.
Unchanged selections retain their enrollment cutoffs; newly enabled cells receive
a fresh cutoff. Old queued alerts cannot bypass an unchecked box via broad routes.
Legacy EMA/BB pin-bar copies are excluded from this group's broad route; the grid's
pin-bar row selects the new pullback/reversal rules. NEAR RSI and the new pin bars go only to the explicit NEAR group on every
selected frame. There is no General, market-category or personal-group fallback,
even on a delivery failure. Legacy NEAR EMA/BB pin-bar copies are suppressed;
other assets retain their existing routing. Other NEAR strategies such as RSI + PB
are outside this subscription change.
Sources: `web/app.js` (`nearGroupControls`), `telegram_asset_subscriptions.py`,
`telegram_routing.py`, `near_alerts.allows_destination`.

Migration initially enrolls trend pin bars on the existing enabled NEAR RSI
subscription's frames, using the migration time as enrollment. Rerunning preserves
saved settings. It creates independent trend state/signals and demand-state tables.
These alerts use the existing notification queue, photo renderer and per-destination
ledger, with one signal identity per source, strategy version, frame, direction and
candle. Repeated scans do not resend. This feature requires the SQL migration before
scanner/API/UI deployment; the migration and release are now verified below.

For NEAR only, the normal scanner considers active group subscriptions, live signal-service subscribers. Broad shared and personal Telegram routes no
longer count as consumers of NEAR RSI/pin bars because these alerts are group-only. Needed higher
RSI frames remain scanned for a subscribed 5m context consumer; RSI + PB and its
opposing evidence remain separate dependencies. Legacy EMA and BB pin-bar checks
can be skipped when no consumer needs them. If a frame has no strategies left,
the scanner performs no feed fetch or strategy evaluation. Selections are refreshed
on the next cycle; delivery rechecks current settings. A resumed strategy starts
at a fresh cutoff rather than replaying its paused interval. Sources:
`near_alerts.snapshot/needed/plan`, `scanner.scan_once`, `scan_schedule.identity`,
`candle_strategy.scan`. Conservative signal-service demand does not prune by
strategy version or direction; these subscribers may still require inspection.

### Pullback and reversal pin-bar qualification

`trend_pin_bars.py` is independent of existing EMA/BB pin-bar strategies. It uses
five completed pre-pullback candles: at least three of the four close-to-close
changes agree with the trend, and net movement exceeds the mean high-low range
of those five candles. One to twelve subsequent candles may alternate direction, but their closes must
remain at or behind the impulse’s strongest final close and the final pre-signal
close must be against the trend. Including the signal candle's extreme, retracement must be
positive and no more than two-thirds of the trend's first-to-last close move; the signal
close must remain inside the pullback rather than beyond the prior trend close.
A bullish trend requires a dominant lower wick; a bearish trend requires a dominant
upper wick. The dominant wick must exceed twice the body and exceed the other wick;
the short wick is at most 0.66 of the long wick. Body color does not determine bias.
The signal is emitted at pin-bar close, including during an ongoing pullback: no
later candle or breakout confirmation is used. Version: `trend-pin-bars-v3`.

The user’s Bybit NEARUSDT perpetual 15m example at 2026-11-21 04:30 UTC−4 is
verified against saved public OHLC in `tests/fixtures/near-bybit-2026-11-21-0430.json`:
a six-candle mixed pullback with approximately 55.38% retracement qualifies at
04:45 UTC−4 without any later candles. This is a regression example, not a live
feed change: live NEAR stays on Kraken spot. The user accepted the 19:00 reversal and explicitly excluded 13:45 indecision.
Both now have historical regression fixtures; 19:00 qualifies and 13:45 does not.

Reversal pins use the same strict wick/body criteria. The preceding ten candles
must have net movement opposite the pin’s direction exceeding their mean high-low
range. A bearish pin must reach or exceed their highest high; a bullish pin must
reach or fall below their lowest low. No subsequent reversal confirmation is needed.
When one candle qualifies for both setups it emits only one finding, prioritizing
trend pullback. The saved `setup` and Telegram heading distinguish `trend pullback`
from `reversal`. The Settings pin-bar row enables both accepted setups; no indecision
category is enabled. A real Kraken 15m example closing on 2026-11-21 at 17:45
Israel time was reviewed with `Wyckoff stage (estimated): Markup`; the estimate
used only history available at that close, including Kraken volume.

### Wyckoff stage annotation (historical display before swing caption rollout)

NEAR RSI and pin-bar findings save an informational estimate from the same frame,
using only candles closed by the signal's timestamp. Where retained (see the
standard Pin Bar exception above), the Telegram line is
`Wyckoff stage (estimated): Accumulation`, Markup, Distribution, Markdown or Unclear.
It does not gate signals or claim a full Wyckoff schematic/phase identification.
`kraken_feed.fetch_kraken` retains finite nonnegative volume from OHLC element 6,
keyed by candle start, excludes the final uncommitted bar and uses the existing
paced request. There is no separate volume request. Invalid/missing volume does
not block an otherwise valid price signal; the line explicitly says `no volume`.
Volume is attached to the fetched snapshot and summarized in the saved finding's
annotation, not retrofitted into the historical OHLC cache.

`wyckoff_context.analyze` requires 40 completed candles. The latest 20 define mean
high-low range, net move and directional efficiency (absolute net move divided by
sum of absolute close changes). A move of at least three mean ranges with efficiency
at least 0.35 estimates Markup/Markdown. Otherwise a range with net movement at most
two mean ranges and total width at most eight mean ranges can estimate Accumulation
following a preceding 20-candle decline of at least three mean ranges, or Distribution
after an equivalent rise. Range estimates additionally require valid volume on all
40 candles, positive total volume and recent volume-weighted close-location pressure
at least +0.10 or at most -0.10 respectively. Other cases remain Unclear. These are
explicit implementation heuristics, not thresholds prescribed by Wyckoff.
Sources: [Kraken OHLC](https://docs.kraken.com/api-reference/market-data/get-ohlc-data),
[Wyckoff method](https://www.wyckoffanalytics.com/wyckoff-method/),
`wyckoff_context.py`, `near_alerts.annotation`, `platform_app.message`,
`trend_pin_bars.message`, `pin_bars.message`.

The final marked-example revision passed all 12 focused engine/database/settings
tests, all 16 UI tests and the dashboard build. Both accepted historical candles
qualify using only data through their own closes; the excluded 13:45 candle fails.

Local verification: the integrated 80-test backend suite passed against disposable
PostgreSQL; five focused engine tests (including an added range/volume test) and 16
UI tests passed. Browser interaction verified the real settings component with
mock data and its checkbox/save feedback. Real Kraken NEAR/USD history supplied
three 5m examples (two bearish, one bullish), without replaying them into queues.
No production settings, alerts or orders were changed during this verification.

### Production verification — 2026-11-21

Deployed source `410b93ad041352061caef87da4564a1ac065eb40` from branch
`codex/near-notification-controls` to `trading-linux:/home/ido/apps/trading-bot-postgres`
and the existing scanner/API services. Applied `cloud/near-group-preferences.sql`
to `trading_runtime` after verifying a private database backup. Health and installed
source matched UI fingerprint `4af21f3a4d4e3544` and scanner `758bf630e4d515b1`;
exactly one scanner owned the worker lock. The authenticated owner API read passed.
The sole destination is `-1004484031372`; RSI and new pin bars are selected on
5m, 15m, 30m, 1h, 4h, daily and weekly. All seven pin-bar baselines initialized
naturally. Legacy pin-bar calculations still run where live signal-service subscribers
need them, but their NEAR Telegram copies remain suppressed. Higher-timeframe RSI
context remains an independent scan consumer.

Cloudflare Pages production deployment `22040f83-8a33-4fe4-80d9-8f068464a7df`
serves the exact built assets at https://app.family-trading-bot.dynv6.net with the
existing Clerk configuration unchanged. The deployment metadata records the exact
source SHA; Pages' production branch metadata remains `codex/clerk-auth`.
[Pages deployment](https://22040f83.family-trading-bot-dashboard.pages.dev).
[Linux/Windows builds and frozen-app smoke tests](https://github.com/idodidodi/trading-bot/actions/runs/44953509127)
and [desktop checks](https://github.com/idodidodi/trading-bot/actions/runs/44953509054)
passed on that SHA, as did the external Workers build check. The legacy publication
job remained intentionally disabled. No test alerts or orders were sent; these checks
do not claim receipt of a future qualifying alert. Wyckoff labels remain estimates.

The implementation and historical regression fixtures are committed in the isolated
checkout `/private/tmp/near-notification-ui`; the original working checkout's unrelated
changes were preserved. This post-deployment record is a local documentation update,
not an additional published source revision.

## NEAR/USD five-minute RSI profile (prepared 2026-11-21)

Only the configured asset `NEARUSD`, symbol `NEAR/USD`, on `5m` uses RSI 14
on candle closes with the existing Wilder smoothing. This replaces RSI 3 for
all four plain RSI divergence types: regular/hidden, bullish/bearish. The
Bollinger, pivot, tolerance and closed-candle qualification rules remain unchanged.
Other assets, other NEAR timeframes and RSI + PB retain their existing parameters.
Sources: `rsi_profiles.py`, `scanner.scan_once`, `scanner.indicators`.

The profile has its own version and scan-state identity. Its first scan establishes
a fresh baseline without sending historical matches. Only that profile is scanned
for NEAR 5m; no parallel RSI 3 path is enabled. The delivery worker cancels pending
or retrying plain NEAR 5m RSI 3 queue rows before routing. Findings and completed
sent ledgers remain intact. Existing pivot-close event grouping and per-recipient
deduplication still apply: multiple comparisons for one event send once, while
regular and hidden events remain distinct. Sources: `platform_app.delivery_worker`,
`platform_app.signal_alert_event`, `telegram_asset_subscriptions.deliver_subscriptions`.

Stored-history Python and legacy cloud replay entrypoints apply the same scoped
profile; Python replay rows expose their effective rules. CSV upload replay still
supports 1h and above only. Generic detection engines remain parameter-driven so
RSI + PB keeps its own rules. No broker execution allowlist is changed: a pinned
older strategy version does not authorize execution of the new RSI14 version.
Sources: `backtest.replay`, `cloud/functions/backtests/engine.mjs`,
`cloud/functions/backtests/index.ts`, `csv_backtests.parse`, `signal_contract.py`.

Production was read-only verified at source `96decf4536c5eb0d32b913767e9f70ae87a0dbf1`
before this change. The enabled NEAR-only subscription now points to supergroup
`-1004484031372`, following migration of the original group `-5412729128`.
It retains 5m, 15m, 30m, 1h, 4h, daily and weekly. The earlier migration recovery
verified bot membership and natural delivery; this change does not reset enrollment,
change routing or send test messages. Group renaming alone does not change routing.
The RSI14 override described above remains local until explicitly approved and
verified deployed; it does not claim a change to current production calculations.

Local verification: 65 Python tests passed against a fresh disposable PostgreSQL
database, plus both JavaScript replay suites. Coverage includes all four divergence
types, Wilder close calculation, scoped parameters, a fresh scanner baseline,
restart deduplication, old queue cancellation and one subscribed delivery for
multiple comparisons. Telegram transport was mocked; no test alerts were sent.


## Staged Clerk authentication and personal settings

The opt-in Clerk browser mode sends personal-setting requests to the configured
Linux API. `clerk_auth.SessionVerifier` maps a verified Clerk subject to the
existing application UUID through an administrator-controlled mapping;
`clerk_dashboard_api.Gateway.dispatch` sets this UUID as the transaction-local
`auth.uid()` identity and retains the existing SQL membership/role checks.
Browser-supplied user IDs and email/metadata claims do not select recipients or
grant access. The gateway's database role cannot create or alter these mappings.
Session changes clear the UI and invalidate pending responses. Tests against a
disposable database verify separate owner/viewer/editor preference rows and
rejection of cross-user edits. This implementation is not deployed; production
still uses Supabase authentication and existing Telegram routing/delivery state.
Full local runtime migration and permission-parity verification remain cutover
prerequisites. No signal qualification, queue, notification sound or delivery
behavior is changed by this staged authentication work.

The prepared local runtime cutover keeps the same scanner and Telegram workers,
including pending deliveries, deduplication and callback offsets. Stored-history
replays use the existing `backtest_jobs.worker` queue; CSV uploads use a separate
bounded low-priority process (`local_csv_replay.py`), with no scanner or sender.
`cloud/local-replays.sql` preserves SQL authorization and rechecks CSV save
permissions. Production routing and the final data transfer remain unverified.


## Configuration read freshness

`managed_assets.get` checks both one-time migration flags and the current configuration content hash on every call. Unchanged payloads reuse a process-local parsed copy, while revisions and applied revisions are always read freshly. Changes to payload content are fetched immediately even if an external writer leaves the revision unchanged. Returned configurations are independent copies. Database failures propagate; there is no time-based cache or stale fallback. The migration lock/recheck, explicit strategy opt-outs, worker ownership and effect checks remain authoritative. Sources: `managed_assets.get`, `managed_assets.migrate_rsi_pb`, `managed_assets.migrate_ma_cross`, `postgres_store.assert_worker`.

## Qualification and timing

- RSI findings are validated against the Markdown-derived rules, including close-based divergence, inclusive RSI tolerance, pivot spacing and second-pivot Bollinger-band wick touch. A provisional divergence is available at the pivot candle close. Structural confirmation after the configured right candles remains a finding but does not send another Telegram alert. Legacy clock-review slots are cancelled. Multiple first-pivot references share the logical second-pivot alert identity within their divergence type. Hidden findings have separate identities and a Hidden RSI message label; old records without a type are regular. Sources: `platform_app.py` (`validate_signal`, `Store.insert`, `signal_alert_event`, `signal_alert_delivered`, `delivery_worker`), `scanner.py` (`detect`).
- Scanner baselines, selected-universe start times, continuous-feed gaps and provider freshness gates remain in `scanner.scan_once`. First runs establish a baseline rather than flood Telegram with history. Catch-up findings are summarized, not sent as new signal alerts. No new API subscriber, replay or acknowledgment resets any baseline or queues a Telegram message.
- Pin-Bars and BB Pin-Bars use independently versioned closed-candle rules and the existing selection/baseline cutoff. A newly persisted eligible signal enqueues its existing notification only outside catch-up. BB Pin-Bars share the Pin-Bars routing category. Sources: `pin_bars.py`, `bb_pin_bars.py`, `candle_strategy.py:12` (`scan`).
- RSI + PB holds a versioned pending RSI setup and evaluates only its next expected candle, with market/session-aware scheduling. It does not substitute a later candle. Qualification, opposite-wick shape, direction, stale-data protection and missing-next-candle handling remain in `rsi_pb.py:28`, `:37`, `:82`, `:95`, and `:131`. Only new qualifying non-catch-up findings enqueue `rsi-pb:<id>` notifications. Source message rendering: `rsi_pb.message`.
- Daily momentum detection remains available in the dashboard and signal API. This change does not introduce a new momentum Telegram route or emit simulated trade outcomes from the signal service.
- `quiet_hours` is 23:30–06:30 Asia/Jerusalem, with timezone/DST conversion. Existing callers decide when to use silent delivery; the separation does not broaden that policy. Source: `platform_app.py:271` and `send_telegram`.

<<<<<<< HEAD
## Candle diagram delivery (EMA and BB Pin Bars)

Local source sends each `pin-bars:` and `bb-pin-bars:` queued alert as one PNG photo with the existing formatted signal text as its caption. At persistence time, save up to 24 closed OHLC candles ending at the signal candle in `chart_candles`; later delivery uses that snapshot without fetching current data or including candles after the signal. The diagram outlines the signal candle, shows OHLC prices and the Israel-time confirmation, and uses green/red bodies for close versus open (body color does not define signal bias). Existing stored signals without a snapshot render their single saved OHLC candle. No schema migration or qualification/version change is required.

The photo uses the existing routed delivery reservation and message ID, personal eligibility/preferences, shared fallback, sound controls and retry behavior. A missing signal or rendering/upload error leaves delivery pending for the existing retries; no separate text-only success is recorded. Dry runs do not render or upload. Rendering is deferred until the routed sender is called, after timeframe exclusion and recipient eligibility checks; suppressed five-minute events never render a photo. Other strategy alerts retain their existing format. Done/Undo edits photo captions and deletion removes the complete photo message; durable original captions survive listener restarts. Legacy checklist controls also edit captions. Telegram captions are limited to 1,024 UTF-16 units in the sender; oversize captions fail before upload. Ambiguous accepted sends retain the existing at-least-once limitation.

Sources: `pinbar_chart.py` (`snapshot`, `render`, `notification_sender`, `photo_request`), `candle_strategy.py` (`scan`), `platform_app.py` (`delivery_worker`, `send_telegram`), `telegram_personal.py` (`prepare_message`), `telegram_dismissal.py` (`edit`, `handle`, `expire`), `telegram_checklist.py` (`prepare`, `handle`). Production rollout is not yet verified. On 2026-11-19 Telegram accepted one preview in each of the owner’s four verified personal Pin Bars groups (Forex, Crypto, Stocks, Other); this does not verify production rollout. Personal preview tests use explicitly labeled synthetic data, silent delivery and no callback controls; production routing and control persistence are tested separately against a disposable database.

=======
## Hidden RSI and exact-asset Telegram subscriptions

Implementation; verify activation against the installed source and subscription row:

- The live RSI scanner and Python/hosted RSI replays include regular and hidden
  divergences. Hidden bullish requires Close[P2] > Close[P1] and
  RSI[P2] ≤ RSI[P1] + 1; hidden bearish requires Close[P2] < Close[P1] and
  RSI[P2] ≥ RSI[P1] − 1. The existing 2–60 spacing, strict closing-price pivots,
  RSI 3/Wilder, BB20/2, and P2 lower-band bullish / upper-band bearish wick touch
  remain. Equal price pivots do not qualify. The inclusive RSI tolerance can
  admit up to one point against the ideal RSI direction, as for regular signals.
- Core regular rules retain version `b4b8c578656c86fb`; the appended skill extension
  is versioned separately. Hidden evidence carries `divergence_type=hidden` and
  `version=rsi-hidden-v1-<core hash>`, which the signal API preserves. Finding IDs,
  Telegram event IDs and previously delivered/suppressed checks distinguish the
  types. Both types alert at pivot close; later structural confirmation is not a
  second Telegram alert. Hidden API lifecycle updates use the hidden version.
- The reusable Python detector remains regular-only unless explicitly enabled.
  RSI + PB, existing chasing consumers, and the regular higher-timeframe context
  stay regular-only. Hidden deliveries do not enroll automatic chasing. No
  executor configuration or version allowlist is changed: the separate NEAR RSI
  demo executor requires explicit reviewed strategy versions, so its existing
  regular-version approval does not authorize hidden signals. Regular baselines,
  regular publication version, and RSI + PB version remain unchanged.
- `cloud/telegram-asset-subscriptions.sql` adds operator-managed subscriptions
  keyed by chat and canonical asset ID. The worker has SELECT only. The additional
  copy requires a provisional pivot-close RSI payload, exact asset/timeframe,
  enabled subscription, and signal close at/after enrollment. Old records without
  an asset ID, other symbols, other strategies, monthly findings for this
  subscription, and pre-enrollment backlog are excluded. Re-enabling through the
  configuration script advances enrollment.
- Copies use the existing destination/event delivery ledger, 90-second leases,
  retries and sound slots; failures stay retryable. They have no General fallback.
  Private-chat Done/Undo belongs to the destination's Telegram user ID. These
  operator subscriptions are independent of personal category/silence preferences;
  disable them in their own subscription row. Dry-run and worker/effects ownership
  still gate external delivery. No manual test message is sent during activation.
- An explicit 5m subscription is the only exception to the existing broad 5m mute.
  Shared/group/category destinations remain suppressed. For 5m, the queue outcome
  still records broad suppression; actual direct-copy success is in
  `telegram_delivery` and the delivery activity log. Other timeframes keep normal
  shared delivery followed by the additional exact-asset copy.

`scripts/configure-near-alerts.py` previews by default; `--apply` uses the
**authoritative runtime database** via `TRADING_CONFIG_DATABASE_URL` (or the
existing `TRADING_DATABASE_URL`). Apply requires an operator connection permitted
to update config and subscriptions; it does not run the scanner. It selects the
existing exact `NEARUSD` / `NEAR/USD` asset, requires its confirmed Kraken feed,
and configures group **Chasing**, Bot API chat **-5412729128** for **5m, 15m, 30m, 1h, 4h, daily, weekly** RSI.
It preserves other assets and existing non-RSI strategy coverage using
`strategy_timeframes`; the asset frame list is the union needed by all strategies,
while the new subscription is limited to the seven requested frames. Existing
monthly RSI scanning/context and other destinations are preserved. The scanner
intersects strategy limits with enabled asset frames. There is no monthly RSI
copy to this new subscription.
The script rejects shared routes already pointing at this chat. Existing personal
references also fail closed unless `--replace-personal-route` is explicitly given;
that option removes only references to this exact group, preserving all other
recipients and destinations. It locks/checks the config revision, commits the
route replacement/config/subscription atomically and reads config/subscription back.
New frames establish their normal no-history-alert baseline. No alert is promised
when data is unavailable or no pattern meets the filters.

Read-only production inspection, 2026-11-20: runtime revision 47 was applied;
NEAR was enabled for monthly/weekly/daily/4h/1h/5m and used Kraken for all except
monthly. The authoritative runtime is PostgreSQL `trading_runtime` on Linux
loopback, with runtime/effects enabled. Read-only Kraken requests returned 720 closed candles for each requested frame
except weekly (231, still above the strategy minimum). Neither shared routing,
the fallback, nor personal registrations targeted 5412729128. The user supplied the Telegram export for private group Chasing (export ID
5412729128). Read-only `getChat` then verified Bot API ID **-5412729128**, title
**Chasing**, type **group**; the positive export ID is not a private-user chat.
`getMe` identified `@idodiTradingBot`. The verified group has one existing personal `chasing` route owned by Telegram
user 8016839817; the approved NEAR-only enrollment replaces that reference using
the explicit flag. Other routes are preserved. This subscription honors the
existing group-dismissal enable setting and uses group dismissal
controls and does not bind buttons to the positive export ID as a user identity.
The Supabase management SQL endpoint was unavailable, but is not the authoritative
configuration destination. These checks changed no production settings and sent
no messages or orders. Deploy the existing Linux scanner/service and the additive
SQL/config changes together; no Cloudflare UI publication is required. Hosted replay
source retains parity but is not proof of an active hosted runtime deployment.

Sources: `scanner.py`, `platform_app.py`, `signal_contract.py`, `signal_service.py`,
`rsi_context.py` (regular context input), `rsi_pb.py`, `managed_assets.py`,
`telegram_routing.py`, `telegram_asset_subscriptions.py`,
`cloud/telegram-asset-subscriptions.sql`, `scripts/configure-near-alerts.py`,
`cloud/functions/backtests/engine.mjs`, `cloud/functions/csv-backtests/rules.mjs`,
`skills/rsi-divergence/SKILL.md`.
>>>>>>> 74f1cc5 (Add hidden RSI divergences and exact NEAR Telegram subscriptions)

## Daily SMA crosses (Golden / Death cross)

- Strategy `ma-cross`: close-based SMA50 and SMA200, evaluated only on completed **daily** candles. Golden/bullish: previous SMA50 ≤ SMA200 and current SMA50 > SMA200. Death/bearish: previous SMA50 ≥ SMA200 and current SMA50 < SMA200. Equality on the current candle does not trigger. Invalid averages do not qualify.
- Require 201 valid closed candles to compare consecutive averages. No price-position, volume, or slope filter. A signal reports both averages, close, source and daily close time; it does not place an order.
- Enable once for all configured assets, including disabled assets without enabling the assets themselves; preserve subsequent strategy opt-outs. New and dynamically selected assets default to this strategy. All existing asset exclusions, market-hours/calendar rules, stock minimum price, provider validation and feed eligibility remain effective.
- Daily scanning is independent of the asset's other strategy timeframes: append a daily check when needed, running only `ma-cross` on that additional timeframe. Do not turn on other strategies for daily or run crosses on intraday/weekly/monthly bars. Missing daily feeds or fewer than 201 candles are reported as unavailable/insufficient history.
- The first eligible scan establishes a baseline without historical alerts. Subsequent cross events use the shared closed-candle strategy persistence and durable queue. Repeated scans/restarts do not enqueue an already recorded event. Catch-up findings are retained without individual Telegram notifications. Persistent below/above status is not a repeating alert; another qualifying crossing can alert.
- Queue prefix `ma-cross:`; independent `ma_cross_state` and `ma_cross_signals`. All markets use the single `other-signals` route (UI label **Other Signals**), separate from the `other.*` market categories. An empty/unavailable destination retries instead of falling back to General. Existing delivery deduplication, sound slots, retries and dismissal behavior apply.
- Personal copies require an explicitly registered `other-signals` personal route and honor that user's preference. Adding the shared destination does not automatically register personal destinations.
- `cloud/ma-cross.sql` upgrades hosted validation, route preferences, daily signal API, runtime tables and existing asset defaults. Apply before the matching worker/UI deployment. The installation's destination is held in routing settings, never hardcoded in application source.
- Local verification on 2026-11-06: Telegram `getChat` confirmed the exported **Other Signals** group identity, and a read-only check found no existing reference in the live shared routes and one personal-route reference. The prepared routing update clears that old personal assignment while retaining unrelated settings. After integrating the current production signal service, 130 targeted backend tests passed in disposable Postgres; all 41 UI tests and the static dashboard build passed. The complete backend suite passed: 545 tests, with one environment-dependent skip; this includes feed activation history requirements. No test messages were sent. Production verification on 2026-11-06: source commit `9483608df49bfd2e432707474ec1a80c05104f05` is running in the existing Linux service with one worker owner, healthy endpoints and matching UI/scanner fingerprints. Cloudflare production version `dcc5dea3-b219-4b59-8748-f5d58317f7c0` serves the exact matching UI. Both OS builds and frozen-app smoke tests passed (the Windows job passed on retry after a Node startup timeout). Shared routing revision 3 contains the dedicated Other Signals destination; the old `crypto_auto_chase` personal assignment is removed. All 34 currently enabled configured assets have `ma-cross`; 8 disabled assets remain disabled. The authenticated daily-signal API passed a read-only smoke check. The first natural scan established EURUSD’s daily baseline without replaying historical crosses; DAX/Colmex reported insufficient daily history (26 candles against 201 required). The initial scan cycle was still progressing, so this is not a claim that every configured feed has enough history or has completed its first baseline. No test alerts or orders were sent.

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

Five-minute (`5m`) signal alerts remain suppressed for shared routes, General fallback, personal category copies and queued retries. The sole new exception is an enabled exact asset/timeframe RSI subscription described above; it sends only to its enrolled destination before the broad-route suppression returns. RSI uses its structured payload; EMA/BB Pin Bars, RSI + PB and SMA-cross notifications resolve their persisted signal payload. Missing queued strategy records delay delivery instead of sending without a timeframe check. Suppression is recorded by the existing worker queue status handling. Previously delivered messages are not removed. Reports, summaries and connection tests retain their existing behavior.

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
