"""Independent, close-time, trend-only named patterns for NEAR and DOGE.

Uses separate storage and the existing market Pin-Bars delivery plumbing,
with its own strategy/version/state. Never mutates another strategy's signals.
"""
import hashlib
import json

import named_candle_context as base

STRATEGY = 'named-candles'
NAME = 'Named Candles — Trend Only'
FRAMES = {'1h': '4h', '4h': 'daily'}
TABLE_PREFIX = 'named_candle'
EXPLANATIONS = {
    'Hammer': 'Lower prices were rejected during a pullback; suggests the uptrend may resume.',
    'Shooting Star': 'Higher prices were rejected during a rally; suggests the downtrend may resume.',
    'Dragonfly Doji': 'Price recovered from a long lower wick to its opening area; possible bullish rejection.',
    'Gravestone Doji': 'Price fell from a long upper wick to its opening area; possible bearish rejection.',
    'Inside Pin Bar': 'A rejection pin stayed inside the prior candle; possible continuation after consolidation.',
    'Pin Bar + Inside Bar': 'An inside candle followed a rejection pin; a pause that may precede trend continuation.',
    'Fakey with Pin Bar': 'An inside-bar range broke against the trend and closed back inside; possible failed countertrend breakout.',
    'Morning Star (gapless)': 'Selling paused, then buyers reclaimed the first body midpoint; possible end of the downward pullback.',
    'Evening Star (gapless)': 'Buying paused, then sellers reclaimed the first body midpoint; possible end of the upward pullback.',
}


def enabled(asset):
    return (asset.get('enabled', True) and not asset.get('catchup_only')
            and asset.get('id') in ('NEARUSD', 'DOGEUSD', 'NEAR/USD', 'DOGE/USD')
            and asset.get('named_candles_enabled', True))


def load_rules():
    rules = dict(timeframes=['1h', '4h'], fast=20, slow=50, atr_period=14,
        pivot_left=2, pivot_right=2, local_leg_bars=3, local_leg_moves=2,
        min_body_fraction=0.10, pin_max_body_fraction=0.35, pin_wick_body_ratio=2.0,
        pin_min_wick_fraction=0.60, pin_max_opposite_fraction=0.10, pin_min_range_atr=0.50,
        pullback_near_atr=0.50, doji_body=0.10, doji_wick=0.80,
        star_first_body_atr=0.50, star_pause_fraction=0.35,
        strategy=STRATEGY, confirmation='pattern_close', higher_trend_required=True)
    rules['version'] = 'named-candles-v1-' + hashlib.sha256(
        json.dumps(rules, sort_keys=True).encode()).hexdigest()[:16]
    return rules


def _pin(bar, rules, doji=False):
    span = bar.high - bar.low
    if span <= 0:
        return None
    body = abs(bar.close - bar.open)
    lower, upper = min(bar.open, bar.close) - bar.low, bar.high - max(bar.open, bar.close)
    if doji:
        if body > rules['doji_body'] * span:
            return None
        minimum = rules['doji_wick'] * span
    else:
        if not rules['min_body_fraction'] * span < body <= rules['pin_max_body_fraction'] * span:
            return None
        minimum = max(rules['pin_wick_body_ratio'] * body, rules['pin_min_wick_fraction'] * span)
    if lower >= minimum and upper <= rules['pin_max_opposite_fraction'] * span:
        return 'bullish'
    if upper >= minimum and lower <= rules['pin_max_opposite_fraction'] * span:
        return 'bearish'
    return None


def _inside(inner, outer):
    return inner.high <= outer.high and inner.low >= outer.low and (inner.high < outer.high or inner.low > outer.low)


def shapes(bars, i, rules):
    """Return (name, direction, first index, rejection-bar index)."""
    bar, previous = bars[i], bars[i - 1]
    pin = _pin(bar, rules)
    result = []
    if pin:
        result.append(('Hammer' if pin == 'bullish' else 'Shooting Star', pin, i, i))
        if _inside(bar, previous):
            result.append(('Inside Pin Bar', pin, i - 1, i))
        mother, inside = bars[i - 2:i]
        if _inside(inside, mother) and mother.low <= bar.close <= mother.high:
            if (pin == 'bullish' and bar.low < mother.low and bar.high <= mother.high
                    or pin == 'bearish' and bar.high > mother.high and bar.low >= mother.low):
                result.append(('Fakey with Pin Bar', pin, i - 2, i))
    doji = _pin(bar, rules, doji=True)
    if doji:
        result.append(('Dragonfly Doji' if doji == 'bullish' else 'Gravestone Doji', doji, i, i))
    previous_pin = _pin(previous, rules)
    if previous_pin and _inside(bar, previous):
        result.append(('Pin Bar + Inside Bar', previous_pin, i - 1, i - 1))
    first, pause = bars[i - 2:i]
    first_body = abs(first.close - first.open)
    if first_body and abs(pause.close - pause.open) <= rules['star_pause_fraction'] * first_body:
        midpoint = (first.open + first.close) / 2
        if (first.close < first.open and max(pause.open, pause.close) <= first.close
                and bar.close > bar.open and bar.close > midpoint):
            result.append(('Morning Star (gapless)', 'bullish', i - 2, None))
        if (first.close > first.open and min(pause.open, pause.close) >= first.close
                and bar.close < bar.open and bar.close < midpoint):
            result.append(('Evening Star (gapless)', 'bearish', i - 2, None))
    return result


def detect(candles, rules, source, symbol, timeframe, higher_candles=()):
    if timeframe not in FRAMES or symbol not in ('NEARUSD', 'DOGEUSD', 'NEAR/USD', 'DOGE/USD'):
        return []
    if len(candles) < 53 or not base._valid(candles) or not base._valid(higher_candles):
        return []
    if any(a.end != b.start for a, b in zip(candles, candles[1:])):
        return []
    features = base._features(candles, rules)
    higher_features = base._features(higher_candles, rules) if higher_candles else []
    higher_index = -1
    events = []
    for i in range(52, len(candles)):
        bar = candles[i]
        while higher_index + 1 < len(higher_candles) and higher_candles[higher_index + 1].end <= bar.end:
            higher_index += 1
        if higher_index < 49:
            continue
        hbar, higher = higher_candles[higher_index], higher_features[higher_index]
        period = (4 if timeframe == '1h' else 24) * 3600000
        if bar.end - hbar.end >= period or any(a.end != b.start for a, b in zip(
                higher_candles[max(0, higher_index - 49):higher_index],
                higher_candles[max(0, higher_index - 49) + 1:higher_index + 1])):
            continue
        accepted = []
        for name, direction, first, rejection in shapes(candles, i, rules):
            context = features[first - 1]
            if context['trend'] != direction or higher['trend'] != direction:
                continue
            atr = context['atr']
            opposite = 'bearish' if direction == 'bullish' else 'bullish'
            # Combos need the pullback before the rejecting pin, stars before the whole pattern.
            leg_at = rejection if rejection is not None else first
            if base._leg(candles, leg_at, rules) != opposite:
                continue
            if rejection is not None:
                pin = candles[rejection]
                if pin.high - pin.low < rules['pin_min_range_atr'] * atr:
                    continue
            elif abs(candles[first].close - candles[first].open) < rules['star_first_body_atr'] * atr:
                continue
            window = candles[first:i + 1]
            high, low = max(b.high for b in window), min(b.low for b in window)
            protecting = context['last_low'] if direction == 'bullish' else context['last_high']
            if not protecting or (low <= protecting['price'] if direction == 'bullish' else high >= protecting['price']):
                continue
            near_ema = low - rules['pullback_near_atr'] * atr <= context['fast_ema'] <= high + rules['pullback_near_atr'] * atr
            level = context['last_high'] if direction == 'bullish' else context['last_low']
            sign = 1 if direction == 'bullish' else -1
            retest = (level and sign * (candles[first - 1].close - level['price']) > 0
                      and low - rules['pullback_near_atr'] * atr <= level['price'] <= high + rules['pullback_near_atr'] * atr)
            if near_ema or retest:
                accepted.append((name, direction, first, context))
        for direction in ('bullish', 'bearish'):
            matches = [s for s in accepted if s[1] == direction]
            if not matches:
                continue
            first = min(s[2] for s in matches)
            names = sorted({s[0] for s in matches})
            identity = [rules['version'], source, symbol, timeframe, direction, bar.start]
            key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
            events.append(dict(strategy=STRATEGY, strategy_name=NAME, version=rules['version'],
                source=source, symbol=symbol, timeframe=timeframe, direction=direction,
                stage='confirmed', status='confirmed', setup_type='pullback_continuation',
                setup_id=key, event_id=key, candle_at=bar.start, pattern_at=candles[first].start,
                pattern_closed_at=bar.end, confirmed_at=bar.end, event_at=bar.end,
                pattern_name=' + '.join(names), pattern_names=names, pattern_candles=i-first+1,
                context=matches[0][3], higher_timeframe_context=higher | dict(timeframe=FRAMES[timeframe]),
                open=bar.open, high=bar.high, low=bar.low, close=bar.close, rules=rules))
    return events


def message(signal, explain=True):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    stamp = datetime.fromtimestamp(signal['confirmed_at']/1000, ZoneInfo('Asia/Jerusalem')).strftime('%d %b %Y %H:%M (Israel)')
    lines = [f'Strategy: {NAME}', f'Pattern: {signal["pattern_name"]}',
        f'{signal["symbol"]} · {signal["timeframe"]} · {signal["direction"].upper()}',
        f'Source: {signal["source"]}',
        f'Trend: {signal["context"]["trend"]} · {signal["higher_timeframe_context"]["timeframe"]}: {signal["higher_timeframe_context"]["trend"]}',
        f'Pattern closed: {stamp} · Close: {signal["close"]:g}']
    if explain:
        lines.extend(f'{name}: {EXPLANATIONS[name]}' for name in signal['pattern_names'])
    return '\n'.join(lines + ['Reported at pattern close · Possible continuation, not a guaranteed move.'])


def duplicate(db, signal):
    """Read other engines only. Equality is exact instrument/frame/side/final bar."""
    for table in ('pin_bar_signals', 'bb_pin_bar_signals', 'rsi_pb_signals', 'trend_pin_bar_signals', 'candle_pattern_signals'):
        if not db.execute('SELECT to_regclass(%s)', ('bot_runtime.' + table,)).fetchone()[0]:
            continue
        row = db.execute(f'''SELECT 1 FROM {table} WHERE payload::jsonb->>'source'=%s
            AND payload::jsonb->>'symbol'=%s AND payload::jsonb->>'timeframe'=%s
            AND payload::jsonb->>'direction'=%s AND payload::jsonb->>'candle_at'=%s
            AND coalesce(payload::jsonb->>'strategy','')<>%s
            AND coalesce(payload::jsonb->>'stage','confirmed')='confirmed' LIMIT 1''',
            (signal['source'], signal['symbol'], signal['timeframe'], signal['direction'], str(signal['candle_at']), STRATEGY)).fetchone()
        if row:
            return True
    return False


def scan(store, asset, timeframe, candles, rules, now, revision=None, catchup=False):
    from managed_assets import for_timeframe
    from scanner import Candle
    if not enabled(asset) or timeframe not in FRAMES:
        return dict(status='disabled')
    candles = [b for b in candles if b.end <= now]
    if len(candles) < 53:
        return dict(status='insufficient history', reason='Need 53 closed candles')
    period = (1 if timeframe == '1h' else 4) * 3600000
    if not base._valid(candles) or any(a.end != b.start for a,b in zip(candles,candles[1:])):
        return dict(status='unavailable', reason='Invalid or missing candles')
    if now-candles[-1].end >= period:
        return dict(status='unavailable', reason='Stale candle history')
    source = source_for(asset)
    higher_asset = for_timeframe(asset.get('_named_context_asset', asset), FRAMES[timeframe])
    if source_for(higher_asset) != source:
        return dict(status='unavailable', reason='Higher timeframe must use the same exact instrument and provider')
    feed = f'{asset["id"]}@{source}@{rules["version"]}@selection:{revision}'
    with store.connect() as db:
        db.require_table('named_candle_state')
        db.require_table('named_candle_signals')
        rows = db.execute('''SELECT start,"end",open,high,low,close FROM candle_cache
            WHERE feed=%s AND timeframe=%s AND "end"<=%s ORDER BY start DESC LIMIT 1000''',
            (source, FRAMES[timeframe], now)).fetchall()
        higher = [Candle(*row) for row in reversed(rows)]
        matches = detect(candles, rules, source, asset['id'], timeframe, higher)
        state = db.execute('SELECT last_end FROM named_candle_state WHERE feed=%s AND timeframe=%s', (feed,timeframe)).fetchone()
        cutoff = state[0] if state else candles[-1].end
        if state and cutoff < candles[0].start:
            return dict(status='unavailable', reason='Polling gap requires candle backfill')
        new = suppressed = 0
        for signal in matches:
            if signal['confirmed_at'] <= cutoff:
                continue
            signal |= dict(scan_feed=feed, selection_revision=revision)
            is_duplicate = duplicate(db, signal)
            signal['suppressed_duplicate'] = is_duplicate
            key = hashlib.sha256((feed + signal['event_id']).encode()).hexdigest()
            inserted = db.execute('INSERT INTO named_candle_signals VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',
                (key, signal['confirmed_at'], json.dumps(signal))).rowcount
            new += inserted
            suppressed += int(bool(inserted and is_duplicate))
            if inserted and not catchup and not is_duplicate:
                if remember_route(db, 'notification:' + STRATEGY + ':' + key):
                    db.execute('INSERT INTO notification_queue(id,text) VALUES(%s,%s) ON CONFLICT DO NOTHING',
                        (STRATEGY + ':' + key, message(signal, asset.get('named_candles_explanations', True))))
        db.execute('''INSERT INTO named_candle_state AS saved VALUES(%s,%s,%s)
            ON CONFLICT(feed,timeframe) DO UPDATE SET last_end=GREATEST(saved.last_end,excluded.last_end)''',
            (feed,timeframe,candles[-1].end))
    return dict(status='scanned' if state else 'baseline set', new_signals=new,
        suppressed_duplicates=suppressed, candles=len(candles), historical_matches=len(matches),
        last_closed_at=candles[-1].end, higher_context='available' if len(higher)>=50 else 'unavailable')


def delivery_eligible(db, key):
    from managed_assets import for_timeframe
    row = db.execute('SELECT payload FROM named_candle_signals WHERE id=%s', (key.partition(':')[2],)).fetchone()
    config = db.execute('SELECT revision,payload FROM managed_config WHERE id=1').fetchone()
    if not row or not config:
        return False
    signal = json.loads(row[0])
    if signal.get('strategy') != STRATEGY or signal.get('selection_revision') != config[0] or duplicate(db,signal):
        return False
    return any(enabled(asset) and asset['id']==signal['symbol']
        and signal['timeframe'] in FRAMES and source_for(for_timeframe(asset, signal['timeframe']))==signal['source']
        for asset in json.loads(config[1]).get('assets',[]))


def source_for(asset):
    return f"{asset['provider']}:{asset.get('exchange') or 'configured'}:{asset.get('symbol') or asset['id']}"


def remember_route(db, event):
    from telegram_routing import validate
    routes = db.execute('SELECT bot_runtime.read_routes()').fetchone()[0]['routes']
    chat = validate(routes)['crypto.pin-bars']
    if not chat:
        return False
    row = db.execute("""INSERT INTO telegram_event_routes(event,market,strategy,chat,general)
        VALUES(%s,'crypto',%s,%s,'') ON CONFLICT(event) DO NOTHING RETURNING chat""",
        (event, STRATEGY, chat)).fetchone()
    return row == (chat,)


def deliver(store, token, text, event, send, silent=False, notification_key=None):
    from telegram_routing import validate
    from telegram_delivery import deliver as deliver_message
    from telegram_checklist import group_dismissal_enabled
    from functools import partial
    key = notification_key or event.removeprefix('notification:')
    with store.connect() as db:
        if not delivery_eligible(db, key):
            return 'suppressed'
        current = validate(db.execute('SELECT bot_runtime.read_routes()').fetchone()[0]['routes'])['crypto.pin-bars']
        row = db.execute('SELECT strategy,chat,general FROM telegram_event_routes WHERE event=%s', (event,)).fetchone()
        if not current or row != (STRATEGY,current,''):
            return 'suppressed'
    sender = partial(send, dismissal_user_id=0) if group_dismissal_enabled() else send
    return deliver_message(store, token, current, text, event, sender, silent=silent)
