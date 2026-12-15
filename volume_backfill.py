"""Review or append verified signal volume. Never update original findings or queue alerts."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import datetime, timezone
import hashlib
import io
import json
import math
from pathlib import Path

import signal_volume as volume

TABLES = ('signals', 'pin_bar_signals', 'bb_pin_bar_signals', 'trend_pin_bar_signals',
          'ma_cross_signals', 'named_candle_signals', 'candle_pattern_signals', 'rsi_pb_signals')
PERIOD = {'1m':60000, '5m':300000, '15m':900000, '30m':1800000, '1h':3600000,
          '4h':14400000, 'daily':86400000, 'weekly':604800000}


def exists(db, name):
    return db.execute('SELECT to_regclass(%s)', ('bot_runtime.'+name,)).fetchone()[0] is not None


def inventory(db):
    """Return all historical feed/frame combinations needing a source file."""
    has_volume = exists(db, 'signal_volume')
    groups = {}
    for table in TABLES:
        if not exists(db, table):
            continue
        exclude = (f"""WHERE NOT EXISTS (SELECT 1 FROM signal_volume v WHERE
                    v.signal_table='{table}' AND v.signal_id=s.id AND v.version={volume.VERSION})"""
                   if has_volume else '')
        for feed, frame, count, begin, end in db.execute(f"""
            SELECT coalesce(p->>'source',p->>'symbol'),p->>'timeframe',count(*),
                   min((p->>'confirmed_at')::bigint),max((p->>'confirmed_at')::bigint)
            FROM (SELECT payload::jsonb p FROM {table} s {exclude}) items GROUP BY 1,2"""):
            old = groups.get((feed,frame), (0, begin, end))
            groups[feed,frame] = old[0]+count, min(begin, old[1]), max(end, old[2])
    return groups


def stamp(text):
    text = text.strip()
    if text.isdigit():
        return int(text) * (1000 if len(text) <= 10 else 1)
    dt = datetime.fromisoformat(text.replace('Z', '+00:00'))
    if dt.tzinfo is None:
        raise ValueError('Use UTC epoch timestamps or explicit timezone offsets')
    return int(dt.timestamp()*1000)


def read_csv(path, feed, frame, ticker):
    """TradingView exports require a caller-confirmed exact venue and instrument."""
    if not feed.startswith('kraken:Kraken:') or frame not in PERIOD:
        raise ValueError('Only fixed Kraken intervals support external CSV reconstruction')
    pair = feed.split(':')[-1]
    # Do not guess a mapping between spot, index and perpetual symbols.
    expected = 'KRAKEN:'+pair.replace('/', '')
    if pair.startswith('PF_'):
        expected = 'KRAKEN:'+pair[3:]+'.PM'
    if ticker != expected:
        raise ValueError('Exchange or instrument mismatch. Verify the native contract first.')
    raw = Path(path).read_bytes()
    rows = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    headers = [k.strip().lower() for k in rows.fieldnames or []]
    if len(set(headers)) != len(headers) or not {'time','open','high','low','close','volume'} <= set(headers):
        raise ValueError('Expected unique Time, Open, High, Low, Close, Volume fields')
    rows.fieldnames = headers
    data = {}
    for row in rows:
        t = stamp(row['time'])
        if t in data or ('closed_at' in headers and stamp(row['closed_at']) != t+PERIOD[frame]):
            raise ValueError('Duplicate or inconsistent candle boundary')
        prices = tuple(float(row[k]) for k in ('open','high','low','close'))
        v = volume.number(row['volume'])
        if v is None or not all(math.isfinite(p) and p > 0 for p in prices):
            raise ValueError('Invalid OHLCV value')
        data[t] = (prices, v)
    times = sorted(data)
    if not times or any(b-a != PERIOD[frame] for a,b in zip(times,times[1:])):
        raise ValueError('Empty export, missing intervals or incorrect timeframe')
    # Without explicit close times the last CSV row may still be forming.
    if 'closed_at' not in headers:
        if len(times) < 2:
            raise ValueError('Need two timestamps to verify the interval')
        del data[times[-1]]
    return data, dict(ticker=ticker, sha256=hashlib.sha256(raw).hexdigest())


def archived(db):
    sources = defaultdict(dict)
    if not exists(db,'alert_followup_tracks'):
        return sources
    for feed, frame, values in db.execute("""SELECT source,payload->>'timeframe',
           payload->'asset'->'_volumes' FROM alert_followup_tracks
           WHERE source LIKE 'kraken:Kraken:%' AND payload->'asset'->'_volumes' IS NOT NULL"""):
        series = sources[feed,frame]
        for key, value in (values or {}).items():
            t, v = int(key), volume.number(value)
            # A revised bar remains ineligible even if a later copy agrees.
            series[t] = v if series.get(t,v) == v else None
    return sources


def verified_bars(rows, feed, frame, saved, external=None):
    """Keep gaps and conflicts visible in the indicator window."""
    bars = []
    perpetual = feed.split(':')[-1].startswith('PF_')
    for start, end, *prices in rows:
        value = saved.get(start)
        if external is not None:
            ohlc, candidate = external.get(start, (None,None))
            if ohlc != tuple(prices) or start in saved and value != candidate:
                value = None
            else:
                value = candidate
        if end-start != PERIOD[frame]:
            value = None
        bars.append(volume.bar(start, end, *prices, volume=value,
                               kind='provider' if perpetual else 'base',
                               source='kraken:perpetual' if perpetual else 'kraken:spot'))
    return bars


def agrees(s, by_start, event):
    if event is None or event.volume is None:
        return False
    if s.get('pivot2') is not None and s.get('signal_status') == 'provisional' and s['pivot2'] != event.start:
        return False
    if s.get('candle_at') is not None and s['candle_at'] != event.start:
        return False
    for k in ('open','high','low','close'):
        if k in s and s[k] != getattr(event,k):
            return False
    for ref in s.get('divergences') or [s]:
        for i in ('1','2'):
            key = 'pivot'+i
            if key in ref:
                b = by_start.get(ref[key])
                if b is None or b.end > event.end or b.close != ref.get('price'+i):
                    return False
                if ref.get(key+'_closed_at',b.end) != b.end:
                    return False
    return True


def reconstruct(db, feed, frame, saved, *, external=None, evidence=None, apply=False):
    rows = db.execute('''SELECT start,"end",open,high,low,close FROM candle_cache
                         WHERE feed=%s AND timeframe=%s ORDER BY start''', (feed,frame))
    bars = verified_bars(rows, feed, frame, saved, external)
    by_start = {b.start:b for b in bars}
    by_end = {b.end:b for b in bars}
    counts = Counter()
    has_volume = exists(db, 'signal_volume')
    if apply and not has_volume:
        raise ValueError('Install cloud/signal-volume.sql first')
    for table in TABLES:
        if not exists(db, table):
            continue
        exclude = (f"""AND NOT EXISTS (SELECT 1 FROM signal_volume v WHERE
                   v.signal_table='{table}' AND v.signal_id=s.id AND v.version={volume.VERSION})"""
                   if has_volume else '')
        records = db.execute(f"""SELECT id,payload::jsonb FROM {table} s
            WHERE coalesce(payload::jsonb->>'source',payload::jsonb->>'symbol')=%s
            AND payload::jsonb->>'timeframe'=%s {exclude}""", (feed,frame))
        for key, s in records:
            event = by_end.get(s['confirmed_at'])
            if not agrees(s, by_start, event):
                counts['unmatched'] += 1
                continue
            info = volume.snapshot(s,bars)
            info['evidence'] = evidence or dict(source='alert_followup_tracks')
            if apply:
                volume.save(db, table, key, s, info, origin='reconstructed')
            counts['eligible'] += 1
            counts['with_rvol'] += int(info['event']['rvol_20'] is not None)
    return dict(counts)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply', action='store_true', help='Append verified records in one transaction')
    parser.add_argument('--csv', type=Path)
    parser.add_argument('--feed')
    parser.add_argument('--timeframe')
    parser.add_argument('--ticker', help='Exact exchange:ticker confirmed from the chart')
    args = parser.parse_args()
    if any((args.csv,args.feed,args.timeframe,args.ticker)) and not all((args.csv,args.feed,args.timeframe,args.ticker)):
        parser.error('Supply --csv, --feed, --timeframe and --ticker together')
    import psycopg
    from postgres_store import settings
    with psycopg.connect(settings(), options='-c search_path=bot_runtime,pg_catalog -c statement_timeout=30000') as db:
        if not args.apply:
            db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        sources = archived(db)
        targets = [(args.feed,args.timeframe)] if args.csv else sorted(sources)
        for feed,frame in targets:
            data,meta = read_csv(args.csv,feed,frame,args.ticker) if args.csv else (None,None)
            counts = reconstruct(db,feed,frame,sources.get((feed,frame),{}),
                                 external=data,evidence=meta,apply=args.apply)
            print(json.dumps(dict(feed=feed, timeframe=frame, dry_run=not args.apply, **counts)))


if __name__ == '__main__':
    main()
