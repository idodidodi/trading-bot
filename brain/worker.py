"""Shadow-only projection of the committed signal stream. No execution client."""
import logging
import math
from statistics import median
import os
import time

import psycopg


LOOKBACK = 20
MIN_RANGES = 4
MIN_EFFICIENCY = 0.60
MIN_ALIGNED = 13


def momentum(bars):
    """Classify completed bars in chronological order, excluding the pin."""
    if len(bars) != LOOKBACK:
        return 'unknown'
    for high, low, close in bars:
        if (not all(v is not None and math.isfinite(v) for v in (high, low, close))
                or not low <= close <= high):
            return 'unknown'
    typical = median(high - low for high, low, _ in bars)
    steps = [b[2] - a[2] for a, b in zip(bars, bars[1:])]
    net = bars[-1][2] - bars[0][2]
    if (typical <= 0 or abs(net) < MIN_RANGES * typical
            or abs(net) < MIN_EFFICIENCY * sum(map(abs, steps))
            or sum((step > 0 if net > 0 else step < 0) for step in steps) < MIN_ALIGNED):
        return 'neutral'
    return 'bullish' if net > 0 else 'bearish'


def snapshot_momentum(db, event):
    start = event['evidence'].get('candle_at')
    trend = 'unknown'
    if type(start) is int and 0 < start < event['occurred_at']:
        rows = db.execute("""
            SELECT high, low, close FROM bot_runtime.candle_cache
            WHERE feed=%s AND timeframe=%s AND start < %s AND "end" <= %s
            ORDER BY start DESC LIMIT %s
            """, (event['instrument']['source'], event['timeframe'], start, start,
                  LOOKBACK)).fetchall()
        trend = momentum(rows[::-1])
    db.execute("""INSERT INTO brain.pin_momentum VALUES (%s, %s)
                  ON CONFLICT DO NOTHING""", (event['signal_id'], trend))


def apply_event(db, cursor, event):
    if event['contract_version'] != 1:
        raise ValueError(f'Unsupported contract at cursor {cursor}')
    if event['origin'] != 'live' or event['strategy'] not in ('rsi', 'pin-bars'):
        return
    if event['kind'] not in ('detected', 'updated', 'invalidated'):
        raise ValueError(f'Unknown lifecycle at cursor {cursor}')
    db.execute("""
        INSERT INTO brain.signals
            (signal_id, last_cursor, source, direction, strategy, timeframe, occurred_at, active)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (signal_id) DO UPDATE SET
            last_cursor = excluded.last_cursor,
            active = brain.signals.active AND excluded.active
        """, (event['signal_id'], cursor, event['instrument']['source'],
              event['direction'], event['strategy'], event['timeframe'],
              event['occurred_at'], event['kind'] != 'invalidated'))

    if event['strategy'] == 'pin-bars' and event['kind'] != 'invalidated':
        snapshot_momentum(db, event)


def drain(db, page_size=500):
    while True:
        with db.transaction():
            last, = db.execute('SELECT last_cursor FROM brain.checkpoint FOR UPDATE').fetchone()
            rows = db.execute("""
                SELECT cursor, payload FROM bot_runtime.signal_events
                WHERE cursor > %s ORDER BY cursor LIMIT %s
                """, (last, page_size)).fetchall()
            if not rows:
                return
            for cursor, event in rows:
                if cursor != last + 1:
                    raise ValueError(f'Missing signal cursor {last + 1}')
                apply_event(db, cursor, event)
                last = cursor
            db.execute('UPDATE brain.checkpoint SET last_cursor = %s', (last,))
            db.execute("SELECT pg_notify('brain_shadow_ready', '')")
        if len(rows) < page_size:
            return


def listen(dsn):
    # Subscribe before catching up. Keep the listening socket dedicated so
    # commands on the writer cannot consume notifications between batches.
    with psycopg.connect(dsn, autocommit=True) as listener, \
            psycopg.connect(dsn, autocommit=True) as writer:
        listener.execute('LISTEN brain_signal_ready')
        drain(writer)
        for _ in listener.notifies():
            drain(writer)


if __name__ == '__main__':
    while True:
        try:
            listen(os.environ['BRAIN_DATABASE_URL'])
        except psycopg.OperationalError:
            logging.exception('Brain disconnected, retrying in five seconds')
            time.sleep(5)
