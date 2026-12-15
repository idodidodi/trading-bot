# Signal Performance Reviewer

Open [index.html](index.html) locally. It starts with two sample groups. Choose **Open review snapshot** to replace the samples with local data. Reopen a fresh export to update the view. Nothing is uploaded or persisted by the page.

## Export a snapshot

Use Python with psycopg 3 on a machine with authorized PostgreSQL access. Set `REVIEW_DATABASE_URL` to a dedicated read-only connection. It needs schema usage, execution of `bot_runtime.read_routes()`, and SELECT on the runtime signal tables in `snapshot.py`, notification_queue, telegram_event_routes, telegram_delivery, and candle_cache. No migration or scanner process is needed.

```sh
umask 077
python3 signal-reviewer/snapshot.py --bot-id "$NUMERIC_BOT_ID" --days 7 > "$HOME/reviews.json"
```

Supply only the numeric ID for the sending bot. Keep the exported file private and outside the checkout. Group labels come from current routes. Destinations sharing a chat share a tab. Older destinations without a current label get a numbered tab. Only individually recorded signal deliveries with a matching group receipt are included. Digests and personal messages are outside this view. The 1–31 day window filters RSI by receipt into the scanner and other strategies by confirmation. It can omit older open signals.

## Interpretation

The baseline is the cached close at confirmation, which can precede delivery. The reviewer replays available subsequent closed candles of the same feed and timeframe. It compares open-high-low-close and open-low-high-close. When outcomes disagree, the reviewer replaces the earliest disputed candle with exact-feed closed bars in descending order (4h, 1h, 30m, 15m, 5m, 1m), replaying the same signal from its confirmation close. A subdivision must exactly cover the parent with no gaps or overlaps and reproduce its OHLC. Missing or inconsistent subdivisions are skipped. If even the 1m sequence is ambiguous, the return stays unavailable. A known first target is still labeled when only the trailing exit remains uncertain. These paths cannot capture every intrabar reversal or identify moves during gaps between cached candles. Results assume exact threshold fills even across price gaps and exclude fees and slippage. Times are UTC candle closes. An unresolved result stays in Live signals.

Run `node --test signal-reviewer/review.test.cjs` for calculation tests. Run `python3 signal-reviewer/test_snapshot.py` with `DISPOSABLE_REVIEW_DSN` set to an empty, disposable PostgreSQL database only. The test creates and commits a fixture schema.

## Hosted dashboard

The Clerk build links to `/signal-reviewer/`. This page has no sample fallback. It polls the authenticated `/api/signal-reviews` operation every minute while visible. The gateway checks installation membership on every request and rejects snapshots older than three minutes. Times are UTC. Missing and ambiguous signals remain unresolved.

On trading-linux the user timer runs `refresh.py` from ~/apps/signal-reviewer with the existing Python environment. Configure REVIEW_BOT_ID (digits only) in the private reviewer.env file. The service uses local Unix peer authentication, a read-only transaction and a private atomic cache at `$XDG_RUNTIME_DIR/signal-reviewer/<installation>.json`. It needs no Telegram credentials, broker, database migration, or scanner restart. Only the hosted HTML, JS and CSS belong on Pages.


## Finer prices

The read-only exporter includes matching lower intervals from candle_cache. On Linux, the optional signal-reviewer-prices user timer runs public_prices.py every five minutes. It uses only public Kraken trade OHLC GET requests for the exact spot pairs and perpetual contracts listed there. It does not authenticate, read the database, or use scanner configuration. It keeps up to eight days in a private runtime file, which can disappear on reboot. The separate snapshot reader prefers database candles on overlap and sends compressed detail to the authenticated browser. The existing one-minute reviewer refresh is unchanged.

Spot history begins with the latest available page per interval and accumulates over time. Futures can page back through the review window. Other providers use cached candles only. Incomplete sessions and mismatched prices remain unresolved if no finer complete series is available. Local snapshot imports work without a network connection.

## Report tab visibility

Only Crypto tabs appear by default. Right-click a report tab and choose **Hide tab**. Use **•••** to show or hide any group, including when all tabs are hidden. Overrides stay in this browser for the current site and apply to subsequent refreshes. This only changes presentation. Every group remains available in the authenticated snapshot.

## Automatic minute review

The snapshot job identifies the first disputed candle for each review after exhausting matching cached intervals. It writes only feed names and time ranges to a private temporary request file. The independent signal-reviewer-minutes user timer checks every five minutes. The next snapshot includes complete minute windows. If a later candle becomes disputed, a subsequent cycle handles it. The browser still checks coverage and prices before accepting any subdivision.

The reader uses existing Colmex MT4 M1 bid exports with the verified UTC policy, Alpaca split-adjusted SIP stock bars, Tiingo XAU/USD, and public Kraken spot trades for older missing spot intervals. Credentialed data requests use the existing Linux provider settings solely on the host. The reader never places orders or modifies trading tables. A private eight-day runtime cache avoids refetching successful intervals and retries incomplete coverage after an hour. Kraken futures continue to use public trade candles. There is no automatic Twelve Data backfill. Unsupported feeds, mismatched prices, gaps, and unresolved minute ties stay unavailable.

## Filtering a group

Select one or more signal timeframes in the TF row. A signal can match any selected timeframe and must meet every additional condition. Use **+ Filter** repeatedly for ranges and combinations. Blank values have no effect. Missing fields require the explicit availability operators. Times are UTC. Percentage comparisons use the displayed two decimals. Filters are kept separately for each group in the current browser tab session, including across reloads. **Clear** resets the selected group's filters. Both review counts reflect the filtered rows.

Signal-specific choices appear when available, including RSI, bands, pivot times, wick and body measures, moving averages, rule parameters, Wyckoff measures and the first five divergence references. The browser receives allowlisted values only. Raw configuration and provider credentials stay on the server.
