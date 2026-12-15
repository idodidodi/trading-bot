"""Export a bounded, read-only snapshot. No scanner imports or Telegram calls."""
import argparse
from collections import defaultdict
from hashlib import sha256
import json
import math
import os
import sys

import psycopg
from psycopg import sql

TABLES = {
    "pin-bars": "pin_bar_signals", "bb-pin-bars": "bb_pin_bar_signals",
    "trend-pin-bars": "trend_pin_bar_signals", "ma-cross": "ma_cross_signals",
    "rsi-pb": "rsi_pb_signals", "candle-patterns": "candle_pattern_signals",
}


def digest(text):
    return sha256(text.encode()).hexdigest()


def divergence_event(signal):
    # Match platform_app.signal_alert_event, including grouped pivot references.
    identity = [signal[key] for key in ("symbol", "timeframe", "direction", "pivot2")]
    identity.append("provisional" if signal.get("signal_status") == "provisional" else "confirmed")
    if signal.get("divergence_type") == "hidden":
        identity.append("hidden")
    return "divergence:" + digest(json.dumps(identity))


def candidates(db, since):
    for (payload,) in db.execute(
        "SELECT payload FROM bot_runtime.signals WHERE status='sent' AND received >= %s ORDER BY received",
        (since / 1000,),
    ):
        signal = json.loads(payload)
        yield divergence_event(signal), "rsi", signal
    for strategy, table in TABLES.items():
        if not db.execute("SELECT to_regclass(%s)", ("bot_runtime." + table,)).fetchone()[0]:
            continue
        query = sql.SQL("""
            SELECT s.id,s.payload FROM bot_runtime.{} s JOIN bot_runtime.notification_queue n
              ON n.id = %s || s.id WHERE n.status='sent' AND s.confirmed_at >= %s
        """).format(sql.Identifier(table))
        for key, payload in db.execute(query, (strategy + ":", since)):
            yield f"notification:{strategy}:{key}", strategy, json.loads(payload)


FRAMES = {"1m": 1, "5m": 5, "15m": 15, "30m": 30, "1h": 60, "4h": 240}


def finer_series(db, series, now, public):
    # Share each finer series across all parent timeframes for the same feed.
    windows = {}
    for (feed, timeframe), at in series.items():
        for frame, minutes in FRAMES.items():
            if minutes < FRAMES.get(timeframe, 1440):
                key = feed, frame
                windows[key] = min(at, windows.get(key, at))
    lower = {}
    for (feed, frame), at in windows.items():
        bars = {row[0]: row for row in public.get(feed, {}).get(frame, [])
                if row[0] >= at and row[1] <= now}
        # Prefer the scanner's exact same feed when both sources have a bar.
        for row in db.execute("""
            SELECT start,"end",open,high,low,close FROM bot_runtime.candle_cache
            WHERE feed=%s AND timeframe=%s AND start >= %s AND "end" <= %s
        """, (feed, frame, at, now)):
            bars[row[0]] = row
        if bars:
            lower.setdefault(digest(feed), {})[frame] = [bars[t] for t in sorted(bars)]
    return lower


# Only signal attributes with defined dashboard use may leave the worker.
FIELDS = """asset market version signal_status alert_timing divergence_type
    pinbar_direction pinbar_relation pattern_name setup_type spacing rsi1 rsi2
    price1 price2 band1 band2 band_touch_price open high low close body upper_wick
    lower_wick fast_ema slow_ema fast_sma slow_sma previous_fast_sma previous_slow_sma
    atr roc_pct score confirmed_at detected_at candle_at pivot1 pivot2 pivot1_closed_at
    pivot2_closed_at pivot_closed_at""".split()


def attributes(signal):
    fields = {}

    def pick(source, names, prefix=""):
        if not isinstance(source, dict):
            return
        for key in names:
            value = source.get(key)
            if isinstance(value, bool):
                value = "Yes" if value else "No"
            if ((isinstance(value, str) and 0 < len(value) <= 128) or
                    (type(value) in (float, int) and math.isfinite(value))):
                fields[prefix + key] = value

    pick(signal, FIELDS)
    pick(signal.get("wyckoff"), ("stage", "move_atr", "efficiency", "volume_pressure",
                                 "volume_available", "estimated"), "wyckoff_")
    pick(signal.get("rules"), ("rsi_profile", "rsi_period", "rsi_tolerance", "band_slope_period",
                               "max_band_slope_pct", "min_spacing", "max_spacing", "pivot_left",
                               "pivot_right", "bb_period", "bb_multiplier", "price_source"), "rule_")
    refs = signal.get("divergences")
    if isinstance(refs, list):
        fields["divergence_count"] = len(refs)
        for index, ref in enumerate(refs[:5], 1):
            pick(ref, ("rsi1", "rsi2", "direction", "price1", "price2", "spacing"), f"ref_{index}_")
    return fields


def snapshot(db, bot_id, days, public=None, feed_names=None):
    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    db.execute("SET LOCAL statement_timeout = '15s'")
    now = db.execute("SELECT floor(extract(epoch from now())*1000)::bigint").fetchone()[0]
    routes = db.execute("SELECT bot_runtime.read_routes()").fetchone()[0]["routes"]
    labels = defaultdict(list)
    for name, chat in sorted(routes.items()):
        if chat and str(chat).startswith("-"):
            labels[chat].append(name.replace(".", " · "))
    events = {}
    for event, strategy, signal in candidates(db, now - days * 86400000):
        events.setdefault(event, (strategy, signal))
    chats = dict(db.execute("""
        SELECT event,chat FROM bot_runtime.telegram_event_routes
        WHERE event = ANY(%s::text[]) AND chat LIKE '-%%'
    """, (list(events),)))
    # Group delivery must have its own receipt. Personal-only and dry runs do not count.
    keys = {digest(bot_id + "\0" + chat) + ":" + digest(event): event
            for event, chat in chats.items()}
    accepted = db.execute("""
        SELECT id FROM bot_runtime.telegram_delivery
        WHERE accepted=1 AND outcome='sent' AND id = ANY(%s::text[])
    """, (list(keys),)).fetchall()
    rows = defaultdict(list)
    series = {}
    for (key,) in accepted:
        event = keys[key]
        strategy, signal = events[event]
        feed = signal.get("source") or signal["symbol"]
        timeframe, at = signal["timeframe"], signal["confirmed_at"]
        if not isinstance(at, int) or at > now:
            continue
        if feed_names is not None:
            feed_names[digest(feed)] = feed
        pair = (feed, timeframe)
        series[pair] = min(at, series.get(pair, at))
        rows[chats[event]].append(dict(symbol=signal["symbol"].split(":")[-1],
            provider=feed.split(":")[0], instrument=feed.split(":")[-1],
            fields=attributes(signal), strategy=strategy, direction=signal["direction"], timeframe=timeframe, at=at,
            series=digest(json.dumps(pair)), feedKey=digest(feed)))
    candles = {}
    for pair, start in series.items():
        candles[digest(json.dumps(pair))] = db.execute("""
            SELECT start,"end",open,high,low,close FROM bot_runtime.candle_cache
            WHERE feed=%s AND timeframe=%s AND start >= %s AND "end" BETWEEN %s AND %s
            ORDER BY start
        """, (*pair, start - 40 * 86400000, start, now)).fetchall()
    groups = []
    for index, chat in enumerate(sorted(set(labels) | set(rows)), 1):
        groups.append(dict(name=" / ".join(labels[chat]) or f"Report group {index}",
                           signals=sorted(rows[chat], key=lambda row: -row["at"])))
    return dict(version=1, asOf=now, groups=groups, candles=candles,
                lower=finer_series(db, series, now, public or {}))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bot-id", required=True, help="Numeric bot ID only, never a token")
    parser.add_argument("--days", type=int, choices=range(1, 32), default=7)
    args = parser.parse_args()
    if not args.bot_id.isdecimal():
        parser.error("Expected numeric bot ID")
    with psycopg.connect(os.environ["REVIEW_DATABASE_URL"], connect_timeout=5,
                         options="-c default_transaction_read_only=on") as connection:
        data = snapshot(connection, args.bot_id, args.days)
    json.dump(data, sys.stdout, allow_nan=False, separators=(",", ":"))
