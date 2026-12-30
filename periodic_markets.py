"""Report-only indices and commodities. No live strategy state or orders."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path

from managed_assets import for_timeframe
from stock_report_pdf import LABELS

DAY = 86_400_000
MINUTE = 60_000
ASSETS = {
    'USOIL': ('Oil', 'colmex', 'USOIL#'),
    'DAX': ('DAX', 'colmex', 'GER40#'),
    'SPX': ('S&P 500 index', 'colmex', 'SPX500#'),
    'DOLLAR_INDEX': ('Dollar Index', 'colmex', 'USDINDEX#'),
    'XAUUSD': ('Gold', 'tiingo', 'XAU/USD'),
}


class Missing(ValueError):
    pass


def utc(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc)


def dax_closure(asset, stamp):
    # GER40# native D1 history 2018–2026 has no bars on these dates.
    date = utc(stamp)
    return asset == 'DAX' and date.month == 12 and date.day in (24, 25, 26, 31)


def closed_date(asset, stamp):
    date = utc(stamp)
    return (date.weekday() >= 5 or (date.month, date.day) in ((12,25), (1,1))
            or dax_closure(asset, stamp))


def combine(start, bars):
    from scanner import Candle
    return Candle(start, bars[-1].end, bars[0].open, max(b.high for b in bars),
                  min(b.low for b in bars), bars[-1].close)


def colmex(asset, now, day, cutoff):
    """Separate D1 file includes shift zero. Never consume an open D1."""
    import colmex_feed
    from colmex_mt4 import history
    from scanner import Candle

    colmex_feed.validate_feed(asset, 'daily')
    reader = colmex_feed.bridge()
    folder = Path(colmex_feed.directory())
    symbol = asset['symbol']
    live = reader.snapshot(folder, symbol, now)
    policy = reader.read_json(os.environ['COLMEX_TIME_POLICY'], 65536)
    data = reader.read_json(folder / f'ColmexReport-{symbol}-86400.json')
    expected = dict(schema=1, source='Colmex MT4', exporter_version='2.20',
                    symbol=symbol, server=live['server'], period_seconds=86400,
                    price_basis='bid', time_basis='broker_server',
                    subscription_revision=live['subscription_revision'])
    if (policy['server'] != live['server'] or any(data.get(k) != v for k,v in expected.items())
            or type(data['exported_at_utc']) is not int
            or not -5 <= now - data['exported_at_utc'] <= 120):
        raise Missing('stale or mismatched export')
    rows = history.validate_rows(data['candles'], 86400)
    history.verify_utc(rows, 86400, policy)
    if (not rows or len(rows) != data['count'] or rows[-1][0] != data['current_bar_server_time']
            or rows[-1][0] > data['exported_at_utc'] or any(r[0] % 86400 for r in rows)):
        raise Missing('invalid daily history')
    daily = [Candle(t*1000, t*1000+DAY, o,h,l,c) for t,o,h,l,c,_ in rows
             if t*1000+DAY <= day]
    minutes = []
    if cutoff:
        # Older oil replays can predate MT4's short minute buffer. Only
        # accept native hours from the same subscription, before the cutoff.
        if symbol == 'USOIL#' and live['candles'][0][0]*1000 >= cutoff:
            hourly = reader.read_json(folder / f'ColmexHistory-{symbol}-3600.json')
            required = dict(expected, period_seconds=3600)
            if (any(hourly.get(k) != v for k,v in required.items())
                    or type(hourly['exported_at_utc']) is not int
                    or not -5 <= now-hourly['exported_at_utc'] <= 120):
                raise Missing('stale or mismatched hourly export')
            hours = history.validate_rows(hourly['candles'], 3600)
            if (not hours or hourly['count'] != len(hours)
                    or not hours[-1][0] < hourly['current_bar_server_time'] <= now+5):
                raise Missing('invalid hourly history')
            selected = [r for r in hours if day <= r[0]*1000 and (r[0]+3600)*1000 <= cutoff]
            history.verify_utc(selected, 3600, policy)
            return daily, [Candle(t*1000,(t+3600)*1000,o,h,l,c) for t,o,h,l,c,_ in selected]
        selected = [r for r in live['candles'] if day <= r[0]*1000 < cutoff]
        history.verify_utc(selected, 60, policy)
        minutes = [Candle(t*1000,t*1000+MINUTE,o,h,l,c) for t,o,h,l,c,_ in selected]
    return daily, minutes


def gold(db, feed, day, cutoff):
    from scanner import Candle
    def cached(frame, start, end):
        return [Candle(*r) for r in db.execute('''SELECT start,"end",open,high,low,close
            FROM candle_cache WHERE asset='XAUUSD' AND feed=%s AND timeframe=%s
            AND start>=%s AND "end"<=%s ORDER BY start''', (feed, frame, start, end))]
    return cached('daily', 0, day), cached('1h', day, cutoff) if cutoff else []


def period_bars(daily, intra, run, day, cutoff, asset):
    from scanner import check_candles
    daily = check_candles(daily, day)
    if any(b.start % DAY or b.end-b.start != DAY for b in daily):
        raise Missing('unaligned daily history')
    latest = day-DAY
    while daily and latest > daily[-1].start:
        if not closed_date(asset, latest):
            raise Missing('latest candle unavailable')
        latest -= DAY
    if not daily or daily[-1].start != latest:
        raise Missing('no history')
    # Discard history before extended feed outages. Keep actual broker bars
    # across short closures, with no inserted flat or interpolated sessions.
    for i in range(len(daily)-1, 0, -1):
        gap = range(daily[i-1].end, daily[i].start, DAY)
        if len(gap) >= 5 and not all(closed_date(asset, t) for t in gap):
            daily = daily[i:]
            break
    if cutoff and not intra and dax_closure(asset, day):
        # A US pre-close job can fall on a German holiday. Retain the
        # latest actual close within that week/month, never a synthetic bar.
        previous, current = utc(latest), utc(day)
        if (run['frame'] == 'weekly' and previous.isocalendar()[:2] != current.isocalendar()[:2]
                or run['frame'] == 'monthly' and previous.month != current.month):
            raise Missing('no trading session this period')
    elif cutoff:
        intra = check_candles(intra, cutoff)
        # Some instruments start after midnight. Require the opening window,
        # bounded gaps and a recent final observation, never a post-cutoff price.
        oil_hours = asset == 'USOIL' and intra and intra[0].end-intra[0].start == 60*MINUTE
        step = 60*MINUTE if asset == 'XAUUSD' or oil_hours else MINUTE
        if (not intra or intra[0].start < day or intra[0].start > day+90*MINUTE
                or any(b.end-b.start != step for b in intra)
                or any(b.start-a.end > 10*MINUTE for a,b in zip(intra,intra[1:]))
                or cutoff-intra[-1].end > 10*MINUTE):
            raise Missing('pre-close data unavailable')
        daily.append(combine(day, intra))
    frame = run['frame']
    if frame == 'daily':
        return daily
    groups = {}
    for bar in daily:
        date = utc(bar.start)
        offset = date.weekday() if frame == 'weekly' else date.day-1
        groups.setdefault(bar.start-offset*DAY, []).append(bar)
    # History may begin mid-period. Never use that first bucket.
    return [combine(start, members) for start,members in list(groups.items())[1:]]


def evaluate(asset, feed, bars, run):
    import scanner, pin_bars, bb_pin_bars, rsi_pb
    modules = {'rsi':scanner, 'pin-bars':pin_bars, 'bb-pin-bars':bb_pin_bars, 'rsi-pb':rsi_pb}
    findings = []
    for key in run['strategies']:
        module = modules[key]
        rules = run['rules'][key]
        minimum = module.minimum_history(rules)
        if len(bars) < minimum:
            findings.append(f'{LABELS[key]} unavailable ({len(bars)}/{minimum})')
            continue
        args = (bars, rules, feed)
        if key == 'rsi':
            signals = module.detect(*args, run['frame'], provisional=True)
        elif key == 'rsi-pb':
            # The live GER40 session clock uses Berlin openings. Report
            # candles have UTC calendar starts, including weekly/monthly.
            # Qualify only the immediately preceding setup, skipping known
            # daily closures but never jumping over a missing trading day.
            previous, last = bars[-2:]
            expected = module.next_start(previous, run['frame'])
            if run['frame'] == 'daily':
                while expected < last.start and closed_date(asset['id'], expected):
                    expected += DAY
            signals = []
            if expected == last.start:
                for setup in module.setups(*args, asset['id'], run['frame']):
                    if setup['pivot2'] == previous.start:
                        match = module.qualify(setup, last)
                        if match:
                            signals.append(match)
        else:
            signals = module.detect(*args, asset['id'], run['frame'])
        directions = {s['direction'] for s in signals if s['confirmed_at'] == bars[-1].end}
        for direction in sorted(directions):
            findings.append(f'{LABELS[key]} {direction}')
    return ', '.join(findings) or 'no matches'


def section(db, assets, run, now):
    frame = run['frame']
    partial = run['mode'] == 'preclose'
    cutoff = run['cutoff'] if partial else None
    day = run['scheduled_at'] // DAY * DAY
    if not partial and frame == 'monthly':
        day = int(utc(day).replace(day=1).timestamp()*1000)
    title = frame.title() + (' · Provisional' if partial else ' · Closed')
    lines = [f'Indices & Commodities · {title} · UTC']
    for key, (label, provider, symbol) in ASSETS.items():
        try:
            if key not in assets:
                raise Missing('not configured')
            asset = for_timeframe(assets[key], 'daily')
            if (not asset.get('enabled', True) or asset['provider'] != provider or asset['symbol'] != symbol
                    or for_timeframe(assets[key], frame)['provider'] != provider
                    or (partial and provider == 'tiingo' and for_timeframe(assets[key], '1h')['provider'] != provider)):
                raise Missing('disabled or source changed')
            feed = f"{provider}:{asset['exchange']}:{symbol}"
            data = gold(db, feed, day, cutoff) if provider == 'tiingo' else colmex(asset, now, day, cutoff)
            bars = period_bars(*data, run, day, cutoff, key)
            if not bars:
                raise Missing('insufficient history')
            holiday = partial and bars[-1].end <= day
            date = utc(bars[-1].end if partial and not holiday else bars[-1].end-1)
            stamp = date.strftime('%d %b %H:%M' if partial and not holiday else '%d %b')
            if holiday:
                stamp += ' (market closed)'
            result = stamp + ' · ' + evaluate(asset, feed, bars[-300:], run)
        except Missing as exc:
            result = str(exc)
        except (OSError, ImportError, ValueError, KeyError, IndexError, TypeError, OverflowError, AttributeError):
            result = 'data unavailable'
        lines.append(f'{label} ({provider.title()}) · {result}')
    return '\n'.join(lines)


def freeze(db, group, prior, now):
    """Attach once per scheduled job, even when a custom batch arrives late."""
    config = db.execute('SELECT payload FROM managed_config WHERE id=1').fetchone()
    if not config:
        return True
    assets = {a['id']:a for a in json.loads(config[0]).get('assets', []) if a.get('id') in ASSETS}
    if not assets:
        return True
    # Stock scans can finish before Tiingo's hourly cache refresh. Give it
    # up to ten minutes without changing the provisional price cutoff.
    first = next(iter(group.values()))
    if (first['mode'] == 'preclose' and assets.get('XAUUSD', {}).get('enabled', True)
            and first['cutoff'] <= now*1000 < min(first['cutoff']+10*MINUTE, first['expires_at']-MINUTE)
            and assets.get('XAUUSD', {}).get('provider') == 'tiingo'):
        if not db.execute('''SELECT 1 FROM candle_cache WHERE asset='XAUUSD'
                AND feed='tiingo:Tiingo-UTC:XAU/USD' AND timeframe='1h' AND "end"=%s''',
                (first['cutoff'],)).fetchone():
            return False
    seen = {key.removeprefix('custom-stocks:') for key, in prior}
    for key in sorted(group, key=lambda k:k.startswith('custom-stocks:')):
        job = key.removeprefix('custom-stocks:')
        if job in seen:
            continue
        seen.add(job)
        run = group[key]
        # A late custom-only batch must use the same detectors as a full batch.
        from stock_reports import schedules
        name = job.split(':')[0]
        strategies = list(run['strategies'])
        if run.get('report_group'):
            strategies = list(schedules(run['scheduled_at']).get(name, run)['strategies'])
        if name == 'monthly' and 'pin-bars' not in strategies and 'custom-stocks:' + job in run['digest_expected']:
            strategies.append('pin-bars')
        run['periodic_markets'] = section(db, assets, dict(run, strategies=strategies), now)
        db.execute('UPDATE stock_report_runs SET payload=%s WHERE id=%s',
                   (json.dumps(run), key))
    return True
