"""Durable 1h/4h parent watches; dedicated 5m RSI(3), no trading effects."""
import hashlib
import json
import time
from collections import defaultdict
from datetime import datetime, time as daytime
from decimal import Decimal
from zoneinfo import ZoneInfo

PREFIX = 'alert-followup:'
PERIOD = 300_000


def installed(db):
    return db.execute("SELECT to_regclass('bot_runtime.alert_followup_routes')").fetchone()[0] is not None


def identity(parts):
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()


def register(db, kind, signal, asset, parent_event=None):
    """Called inside the transaction creating a fresh, live parent alert."""
    if kind not in ('rsi', 'pin-bars') or signal['timeframe'] not in ('1h', '4h'):
        return
    if kind == 'rsi' and (signal.get('divergence_type', 'regular') != 'regular'
                          or signal.get('signal_status') != 'provisional'
                          or signal.get('alert_timing') != 'pivot_close'):
        return
    if not installed(db):
        return
    route = db.execute('SELECT chat,enrolled_at FROM alert_followup_routes WHERE kind=%s AND enabled', (kind,)).fetchone()
    end = signal['confirmed_at']
    if not route or end < route[1]:
        return
    source = f"{asset['provider']}:{asset.get('exchange') or 'configured'}:{asset.get('symbol') or asset['id']}"
    reference = signal['price2'] if kind == 'rsi' else signal['close']
    if reference <= 0:
        return
    key = identity([kind, source, signal['timeframe'], signal['direction'], end])
    if kind == 'rsi':
        from platform_app import signal_alert_event
        parent_event = signal_alert_event(signal)
    payload = dict(asset=asset, parent_event=parent_event, timeframe=signal['timeframe'], parent_at=end,
                   parent_open_at=parent_opening(kind, signal, end),
                   reference=reference, low=signal.get('low'), high=signal.get('high'))
    db.execute('''INSERT INTO alert_followup_tracks(id,kind,source,direction,payload,chat,cursor_at)
        VALUES(%s,%s,%s,%s,%s::jsonb,%s,%s) ON CONFLICT DO NOTHING''',
        (key, kind, source, signal['direction'], json.dumps(payload), route[0], end))


def parent_opening(kind, signal, closed_at):
    """Use native candle boundaries, including shortened exchange sessions."""
    opened = signal.get('pivot2' if kind == 'rsi' else 'candle_at')
    return opened if isinstance(opened, int) and 0 < opened < closed_at else None


def recover_parent_opening(db, track):
    """Older watches omitted the open; recover from the exact stored parent."""
    p = track['payload']
    if p.get('parent_open_at') is not None:
        return
    if track['kind'] == 'pin-bars':
        event = p.get('parent_event') or ''
        if not event.startswith('notification:pin-bars:'):
            return
        row = db.execute('SELECT payload FROM pin_bar_signals WHERE id=%s',
                         (event.removeprefix('notification:pin-bars:'),)).fetchone()
    else:
        row = db.execute("""SELECT payload FROM signals
            WHERE payload::jsonb->>'symbol'=%s AND payload::jsonb->>'timeframe'=%s
            AND payload::jsonb->>'direction'=%s
            AND (payload::jsonb->>'confirmed_at')::bigint=%s
            AND payload::jsonb->>'signal_status'='provisional'
            AND COALESCE(payload::jsonb->>'divergence_type','regular')='regular'
            LIMIT 1""", (track['source'],p['timeframe'],track['direction'],p['parent_at'])).fetchone()
    if not row:
        return
    signal = json.loads(row[0]) if isinstance(row[0], str) else row[0]
    source = signal.get('source') if track['kind'] == 'pin-bars' else signal.get('symbol')
    if (source != track['source'] or signal.get('timeframe') != p['timeframe']
            or signal.get('direction') != track['direction'] or signal.get('confirmed_at') != p['parent_at']):
        return
    opened = parent_opening(track['kind'], signal, p['parent_at'])
    if opened is not None:
        p['parent_open_at'] = opened
        db.execute('UPDATE alert_followup_tracks SET payload=%s::jsonb WHERE id=%s',
                   (json.dumps(p),track['id']))


def cancellation(track, candle, *, closed=True):
    """Decimal comparisons preserve inclusive/exclusive exact percentage edges."""
    p = track['payload']
    price = Decimal(str(p['reference']))
    long = track['direction'] == 'bullish'
    favorable = Decimal(str(candle.high if long else candle.low))
    if (favorable > price * Decimal('1.005') if long else favorable < price * Decimal('0.995')):
        return 'favorable limit crossed (+0.5%)'
    if track['kind'] == 'pin-bars':
        if closed and (candle.close < p['low'] if long else candle.close > p['high']):
            return '5m close beyond parent wick'
    else:
        adverse = Decimal(str(candle.low if long else candle.high))
        if (adverse <= price * Decimal('0.99') if long else adverse >= price * Decimal('1.01')):
            return 'adverse limit reached (-1%)'
    return None


def market_open(asset, at):
    from market_calendar import is_stock, is_forex, forex_market_open, stock_trading_day, stock_close, NY
    if is_stock(asset):
        local = datetime.fromtimestamp(at / 1000, NY)
        return stock_trading_day(local.date()) and daytime(9,30) <= local.time() < stock_close(local.date()).time()
    if is_forex(asset):
        return forex_market_open(at)
    return True


def missing_between(asset, start, end):
    # Closed stock/forex sessions are legitimate gaps. Other markets fail closed.
    return any(market_open(asset, at) for at in range(start, end, PERIOD))


def evaluate(track, candles, divergences, ready_ends=None):
    cursor = track['cursor_at']
    asset = track['payload']['asset']
    matches = {(s['confirmed_at'], s['direction']): s for s in divergences}
    for candle in candles:
        if candle.end <= cursor:
            continue
        if candle.start < cursor or missing_between(asset, cursor, candle.start):
            return dict(status='active', cursor_at=cursor, reason='Missing 5m history; awaiting backfill')
        reason = cancellation(track, candle)
        if reason:
            return dict(status='cancelled', cursor_at=candle.end, reason=reason)
        if ready_ends is not None and candle.end not in ready_ends:
            return dict(status='active', cursor_at=cursor, reason='Insufficient contiguous 5m history for RSI(3)')
        match = matches.get((candle.end, track['direction']))
        if match and candle.end > track['payload']['parent_at']:
            return dict(status='triggered', cursor_at=candle.end, reason=None, signal=match)
        cursor = candle.end
    return dict(status='active', cursor_at=cursor, reason='Awaiting next completed 5m candle')


def message(tracks, signal, links=None):
    def stamp(at):
        return datetime.fromtimestamp(at/1000, ZoneInfo('Asia/Jerusalem')).strftime('%d %b %Y %H:%M Israel')
    first = tracks[0]
    name = 'Pinbar' if first['kind'] == 'pin-bars' else 'RSI'
    lines = [f"{signal['direction'].upper()} {name} Follow-up",
             f"{first['payload']['asset']['id']} · 5m RSI(3) divergence",
             f"Price: {signal['price2']:g} · {stamp(signal['confirmed_at'])}"]
    ordered = sorted(tracks, key=lambda t: (t['payload']['parent_at'], t['payload']['timeframe']), reverse=True)
    for track in ordered[:10]:
        p = track['payload']
        long = track['direction'] == 'bullish'
        movement = (signal['price2']/p['reference']-1)*100*(1 if long else -1)
        boundary = (p['low'] if long else p['high']) if track['kind'] == 'pin-bars' else p['reference']*(.99 if long else 1.01)
        mode = '5m close beyond' if track['kind'] == 'pin-bars' else 'price reaches'
        opened = stamp(p['parent_open_at']) if p.get('parent_open_at') is not None else 'unavailable'
        lines += [f"Parent: {p['timeframe']} · Open: {opened} · Close: {stamp(p['parent_at'])} · Price: {p['reference']:g}",
                  f"Move in signal direction: {movement:+.3f}% · Boundary: {mode} {boundary:g}"]
        if (links or {}).get(track['id']):
            lines.append('Original alert: ' + links[track['id']])
    if len(ordered) > 10:
        lines.append(f'Also matched {len(ordered)-10} earlier parents; references retained in tracking history.')
    lines += [f"Feed: {first['source']}", 'One follow-up per parent; tracking completed.']
    return '\n'.join(lines)


def process(store, ids, candles, rules, now, observed=()):
    from scanner import detect, minimum_history
    profile = rules | dict(rsi_period=3)
    with store.connect() as db:
        rows = db.execute('''SELECT id,kind,source,direction,payload,chat,cursor_at
            FROM alert_followup_tracks WHERE id=ANY(%s) AND status='active' ORDER BY id FOR UPDATE''', (ids,)).fetchall()
        tracks = [dict(zip(('id','kind','source','direction','payload','chat','cursor_at'), row)) for row in rows]
        if not tracks:
            return
        # A missing trading candle breaks indicator history as well as tracking.
        segments = [[]]
        asset = tracks[0]['payload']['asset']
        for candle in candles:
            if candle.end-candle.start > PERIOD:
                raise ValueError('Provider returned a non-5m candle')
            if segments[-1] and missing_between(asset,segments[-1][-1].end,candle.start):
                segments.append([])
            segments[-1].append(candle)
        divergences = []
        ready_ends = set()
        for segment in segments:
            if len(segment) >= minimum_history(profile):
                ready_ends.update(c.end for c in segment[minimum_history(profile)-1:])
                divergences.extend(detect(segment, profile, tracks[0]['source'], '5m', provisional=True))
        groups = defaultdict(list)
        for track in tracks:
            route = db.execute('SELECT chat,enabled FROM alert_followup_routes WHERE kind=%s', (track['kind'],)).fetchone()
            result = evaluate(track, candles, divergences, ready_ends) if route == (track['chat'], True) else dict(
                status='cancelled', cursor_at=track['cursor_at'], reason='Follow-up route disabled or changed')
            if result['status'] == 'active':
                # In-progress OHLC can cancel percentage watches, never a pinbar
                # wick-close watch or create a divergence. Never advance cursor.
                for candle in observed:
                    if (candle.start >= result['cursor_at'] and candle.start <= now < candle.end
                            and candle.end-candle.start <= PERIOD):
                        reason = cancellation(track,candle,closed=False)
                        if reason:
                            result.update(status='cancelled',reason=reason)
                            break
                if result['status'] == 'active' and len(segments[-1]) < minimum_history(profile):
                    result['reason'] = 'Insufficient contiguous 5m history for RSI(3)'
            db.execute('''UPDATE alert_followup_tracks SET status=%s,cursor_at=%s,reason=%s,next_check=%s
                WHERE id=%s''', (result['status'], result['cursor_at'], result['reason'], now+PERIOD, track['id']))
            if result['status'] == 'triggered':
                s = result['signal']
                groups[(track['kind'],track['chat'],s['direction'],s['confirmed_at'])].append((track,s))
        for group, members in groups.items():
            # Same 5m event combines all currently eligible 1h/4h parents.
            key = PREFIX + identity([tracks[0]['source'], *group])
            links = {}
            for track, _ in members:
                recover_parent_opening(db, track)
                parent_event = track['payload'].get('parent_event')
                if parent_event:
                    delivery = db.execute('''SELECT details::jsonb->>'chat_id',details::jsonb->>'message_id'
                        FROM activity_log WHERE event='telegram-delivered'
                        AND details::jsonb->>'event_id'=%s ORDER BY occurred DESC LIMIT 1''', (parent_event,)).fetchone()
                    if delivery and str(delivery[0]).startswith('-100') and str(delivery[1]).isdigit():
                        links[track['id']] = f'https://t.me/c/{delivery[0][4:]}/{delivery[1]}'
            text = message([t for t,s in members], members[0][1], links)
            db.execute('INSERT INTO notification_queue(id,text) VALUES(%s,%s) ON CONFLICT DO NOTHING', (key,text))
            db.execute('''INSERT INTO telegram_event_routes(event,market,strategy,chat,general)
                VALUES(%s,'unknown','alert-followup',%s,'') ON CONFLICT DO NOTHING''', ('notification:'+key,group[1]))
            for track, signal in members:
                db.execute('UPDATE alert_followup_tracks SET event=%s WHERE id=%s', (key,track['id']))


def fetch(asset):
    # No provider fallback: follow-ups must retain the parent instrument/feed.
    from scanner import read_csv, fetch_twelve_data
    from kraken_feed import fetch_kraken
    from oanda_feed import fetch_oanda
    from tiingo_feed import fetch_tiingo
    from alpaca_feed import fetch_alpaca
    from fmp_feed import fetch_fmp
    from yahoo_feed import fetch_yahoo
    from colmex_feed import fetch_colmex
    return {'csv':read_csv, 'twelvedata':fetch_twelve_data, 'kraken':fetch_kraken,
            'oanda':fetch_oanda, 'tiingo':fetch_tiingo, 'alpaca':fetch_alpaca,
            'fmp':fetch_fmp, 'yahoo':fetch_yahoo, 'colmex':fetch_colmex}[asset['provider']](asset,'5m')


def run_due(store, rules, now, stop=None):
    from scanner import check_candles
    from postgres_store import DatabaseError, RETRYABLE, WorkerOwned
    with store.connect() as db:
        if not installed(db):
            return []
        rows = db.execute('''SELECT id,source,payload FROM alert_followup_tracks
            WHERE status='active' AND source IN (SELECT source FROM alert_followup_tracks
                WHERE status='active' AND next_check<=%s) ORDER BY source,id''', (now,)).fetchall()
    sources = defaultdict(list)
    for key, source, payload in rows:
        sources[source].append((key,payload))
    coverage = []
    for source, members in sources.items():
        if stop is not None and stop.is_set():
            break
        asset = members[0][1]['asset']
        ids = [key for key,p in members]
        reason = None
        try:
            raw = fetch(asset)
            candles = check_candles(raw, now)
            process(store, ids, candles, rules, now, observed=[c for c in raw if c.end > now])
        except (DatabaseError, *RETRYABLE, WorkerOwned):
            raise
        except Exception:
            # Never expose provider URLs, credentials or untrusted error payloads.
            reason = '5m feed unavailable or insufficient history; tracking paused'
            with store.connect() as db:
                db.execute('UPDATE alert_followup_tracks SET reason=%s,next_check=%s WHERE id=ANY(%s)', (reason,now+PERIOD,ids))
        with store.connect() as db:
            states = db.execute('SELECT status,reason,cursor_at FROM alert_followup_tracks WHERE id=ANY(%s)', (ids,)).fetchall()
        coverage.append(dict(asset=asset['id'], provider=asset['provider'], symbol=asset.get('symbol',asset['id']),
            timeframe='5m', strategy='alert-followup', status='unavailable' if reason else 'tracking',
            reason=reason, checked_at=now, next_close_at=now+PERIOD,
            followups=[dict(status=s,reason=r,through_at=c) for s,r,c in states]))
        # Respect the strictest existing provider cadence; do not burst new demand.
        delay = 8 if asset['provider']=='twelvedata' else 1
        if stop is not None:
            if stop.wait(delay):
                break
        else:
            time.sleep(delay)
    return coverage


def deliver(store, token, text, event, send, silent=False):
    from telegram_delivery import deliver as deliver_once
    key = event.removeprefix('notification:')
    with store.connect() as db:
        row = db.execute('''SELECT t.chat FROM alert_followup_tracks t
            JOIN alert_followup_routes r ON r.kind=t.kind AND r.chat=t.chat AND r.enabled
            WHERE t.event=%s AND t.status='triggered'
            AND (t.payload->>'parent_at')::bigint>=r.enrolled_at LIMIT 1''', (key,)).fetchone()
    if not row:
        return 'suppressed'
    return deliver_once(store, token, row[0], text, event, send, silent=silent)
