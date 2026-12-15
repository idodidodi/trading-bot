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

The baseline is the cached close at confirmation, which can precede delivery. The reviewer replays available subsequent closed candles of the same feed and timeframe. It compares open-high-low-close and open-low-high-close. Conflicting exits are unavailable. These paths cannot capture every intrabar reversal or identify moves during gaps between cached candles. Results assume exact threshold fills even across price gaps and exclude fees and slippage. Times are UTC candle closes. An unresolved result stays in Live signals.

Run `node --test signal-reviewer/review.test.cjs` for calculation tests. Run `python3 signal-reviewer/test_snapshot.py` with `DISPOSABLE_REVIEW_DSN` set to an empty, disposable PostgreSQL database only. The test creates and commits a fixture schema.

## Hosted dashboard

The Clerk build links to `/signal-reviewer/`. This page has no sample fallback. It polls the authenticated `/api/signal-reviews` operation every minute while visible. The gateway checks installation membership on every request and rejects snapshots older than three minutes. Times are UTC. Missing and ambiguous signals remain unresolved.

On trading-linux the user timer runs `refresh.py` from ~/apps/signal-reviewer with the existing Python environment. Configure REVIEW_BOT_ID (digits only) in the private reviewer.env file. The service uses local Unix peer authentication, a read-only transaction and a private atomic cache at `$XDG_RUNTIME_DIR/signal-reviewer/<installation>.json`. It needs no Telegram credentials, broker, database migration, or scanner restart. Only the hosted HTML, JS and CSS belong on Pages.
