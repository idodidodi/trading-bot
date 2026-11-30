"""Causal named-candle setups, separate from the existing pin-bar strategies.

``detect`` accepts completed, ordered candles. It emits immutable lifecycle
events, not a hindsight view of each setup's final outcome. Only ``confirmed``
events are eligible for the separate, explicitly configured Telegram route.
"""
import hashlib
import json
import math

STRATEGY = 'candle-patterns'
TABLE_PREFIX = 'candle_pattern'
COVERAGE_KEY = 'candle_patterns'


def load_rules():
    rules = dict(
        timeframes=['1h', '4h'], fast=20, slow=50, atr_period=14,
        pivot_left=2, pivot_right=2, local_leg_bars=3, local_leg_moves=2,
        min_body_fraction=0.10, pin_max_body_fraction=0.35,
        pin_wick_body_ratio=2.0, pin_min_wick_fraction=0.60,
        pin_max_opposite_fraction=0.10, pin_min_range_atr=0.50,
        engulf_min_body_atr=0.50, strong_min_body_fraction=0.70,
        strong_close_edge_fraction=0.20, strong_min_range_atr=1.20,
        breakout_bars=20, pullback_near_atr=0.50,
        followthrough_bars=3, structure_bars=6, candidate_alerts=False,
        seed='EMA seeded by first close; ATR Wilder seeded by first 14 true ranges; '
             '50 prior candles; all baselines and pivots precede the whole pattern',
    )
    rules['version'] = 'candle-patterns-v1-' + hashlib.sha256(
        json.dumps(rules, sort_keys=True).encode()).hexdigest()[:16]
    return rules


def minimum_history(rules):
    return max(rules['slow'], rules['atr_period'], rules['breakout_bars'],
               rules['pivot_left'] + rules['pivot_right'] + 1,
               rules['local_leg_bars']) + 1


def _valid(candles):
    for i, bar in enumerate(candles):
        values = (bar.open, bar.high, bar.low, bar.close, bar.start, bar.end)
        if (not all(math.isfinite(v) for v in values)
                or bar.low <= 0 or bar.start >= bar.end
                or not bar.low <= min(bar.open, bar.close) <= max(bar.open, bar.close) <= bar.high
                or (i and candles[i - 1].end > bar.start)):
            return False
    return True


def _features(candles, rules):
    """Each index contains only evidence available by that candle's close."""
    fast = slow = candles[0].close
    atr = None
    true_ranges = []
    highs, lows, result = [], [], []
    broken_bullish_at = broken_bearish_at = None
    left, right = rules['pivot_left'], rules['pivot_right']
    period = rules['atr_period']
    for i, bar in enumerate(candles):
        fast += 2 / (rules['fast'] + 1) * (bar.close - fast)
        slow += 2 / (rules['slow'] + 1) * (bar.close - slow)
        tr = bar.high - bar.low if not i else max(
            bar.high - bar.low, abs(bar.high - candles[i - 1].close),
            abs(bar.low - candles[i - 1].close))
        true_ranges.append(tr)
        if i == period - 1:
            atr = math.fsum(true_ranges) / period
        elif i >= period:
            atr = (atr * (period - 1) + tr) / period
        center = i - right
        if center >= left:
            pivot = candles[center]
            neighbors = candles[center - left:center] + candles[center + 1:i + 1]
            if all(pivot.high > other.high for other in neighbors):
                highs.append(dict(price=pivot.high, pivot_at=pivot.start, available_at=bar.end))
            if all(pivot.low < other.low for other in neighbors):
                lows.append(dict(price=pivot.low, pivot_at=pivot.start, available_at=bar.end))
        trend = 'mixed'
        if len(highs) >= 2 and len(lows) >= 2:
            if highs[-1]['price'] > highs[-2]['price'] and lows[-1]['price'] > lows[-2]['price']:
                trend = 'bullish'
            elif highs[-1]['price'] < highs[-2]['price'] and lows[-1]['price'] < lows[-2]['price']:
                trend = 'bearish'
        # Confirmed pivots necessarily lag price. A broken protecting swing
        # immediately retires that trend, and a rebound alone cannot revive it.
        # Require fresh directional high/low structure after the violation.
        if lows and bar.low < lows[-1]['price']:
            broken_bullish_at = bar.start
        if highs and bar.high > highs[-1]['price']:
            broken_bearish_at = bar.start
        structure_trend = trend
        broken_at = broken_bullish_at if trend == 'bullish' else broken_bearish_at if trend == 'bearish' else None
        if broken_at is not None:
            if highs[-1]['pivot_at'] > broken_at and lows[-1]['pivot_at'] > broken_at:
                if trend == 'bullish':
                    broken_bullish_at = None
                else:
                    broken_bearish_at = None
                broken_at = None
            else:
                trend = 'mixed'
        result.append(dict(
            trend=trend, structure_trend=structure_trend, trend_invalidated_at=broken_at,
            ema_alignment='bullish' if fast > slow else 'bearish' if fast < slow else 'mixed',
            fast_ema=fast, slow_ema=slow, atr=atr,
            last_high=dict(highs[-1]) if highs else None,
            last_low=dict(lows[-1]) if lows else None,
            as_of=bar.end, bars=i + 1,
        ))
    return result


def trend_context(candles, rules=None):
    """Read-only context for a closed higher-timeframe cache supplied by callers."""
    rules = rules or load_rules()
    if len(candles) < rules['slow'] or not _valid(candles):
        return dict(trend='unavailable', ema_alignment='unavailable',
                    as_of=candles[-1].end if candles else None, bars=len(candles))
    return _features(candles, rules)[-1]


def _leg(candles, first, rules):
    preceding = candles[first - rules['local_leg_bars']:first]
    if len(preceding) < rules['local_leg_bars']:
        return 'mixed'
    deltas = [b.close - a.close for a, b in zip(preceding, preceding[1:])]
    change = preceding[-1].close - preceding[0].close
    if change < 0 and sum(delta < 0 for delta in deltas) >= rules['local_leg_moves']:
        return 'bearish'
    if change > 0 and sum(delta > 0 for delta in deltas) >= rules['local_leg_moves']:
        return 'bullish'
    return 'mixed'


def _shapes(candles, i, features, rules):
    """Raw geometry; contextual names are qualified before a setup is created."""
    bar = candles[i]
    span, body = bar.high - bar.low, abs(bar.close - bar.open)
    atr = features[i - 1]['atr']
    if span <= 0 or not atr or atr <= 0:
        return []
    upper = bar.high - max(bar.open, bar.close)
    lower = min(bar.open, bar.close) - bar.low
    shapes = []
    if (rules['min_body_fraction'] * span < body <= rules['pin_max_body_fraction'] * span
            and span >= rules['pin_min_range_atr'] * atr):
        if (lower >= rules['pin_wick_body_ratio'] * body
                and lower >= rules['pin_min_wick_fraction'] * span
                and upper <= rules['pin_max_opposite_fraction'] * span):
            shapes.append(dict(name='Hammer', direction='bullish', first=i, kind='rejection'))
        if (upper >= rules['pin_wick_body_ratio'] * body
                and upper >= rules['pin_min_wick_fraction'] * span
                and lower <= rules['pin_max_opposite_fraction'] * span):
            shapes.append(dict(name='Shooting Star', direction='bearish', first=i, kind='rejection'))
    if (body >= rules['strong_min_body_fraction'] * span
            and span >= rules['strong_min_range_atr'] * atr):
        if bar.close > bar.open and bar.high - bar.close <= rules['strong_close_edge_fraction'] * span:
            shapes.append(dict(name='Strong Bullish Candle', direction='bullish', first=i, kind='strong'))
        elif bar.close < bar.open and bar.close - bar.low <= rules['strong_close_edge_fraction'] * span:
            shapes.append(dict(name='Strong Bearish Candle', direction='bearish', first=i, kind='strong'))
    # The whole two-candle pattern is excluded from its ATR and trend baseline.
    if i >= minimum_history(rules):
        previous = candles[i - 1]
        pair_atr = features[i - 2]['atr']
        if (pair_atr and body >= rules['engulf_min_body_atr'] * pair_atr
                and min(bar.open, bar.close) <= min(previous.open, previous.close)
                and max(bar.open, bar.close) >= max(previous.open, previous.close)
                and (min(bar.open, bar.close) < min(previous.open, previous.close)
                     or max(bar.open, bar.close) > max(previous.open, previous.close))):
            if previous.close < previous.open and bar.close > bar.open:
                shapes.append(dict(name='Bullish Engulfing', direction='bullish', first=i - 1, kind='engulfing'))
            elif previous.close > previous.open and bar.close < bar.open:
                shapes.append(dict(name='Bearish Engulfing', direction='bearish', first=i - 1, kind='engulfing'))
    return shapes


def _setup(candles, i, shapes, features, rules, source, symbol, timeframe):
    """One grouped setup for overlapping matches of the same direction."""
    direction = shapes[0]['direction']
    sign = 1 if direction == 'bullish' else -1
    qualified = [shape for shape in shapes if shape['kind'] == 'strong'
                 or _leg(candles, shape['first'], rules) == ('bearish' if sign == 1 else 'bullish')]
    if not qualified:
        return None
    first = min(shape['first'] for shape in qualified)
    context = dict(features[first - 1])
    trend, atr = context['trend'], context['atr']
    if trend == 'mixed' or not atr or atr <= 0:
        return None
    # Recheck every size rule against the common, earlier baseline when grouping.
    bar = candles[i]
    span, body = bar.high - bar.low, abs(bar.close - bar.open)
    qualified = [shape for shape in qualified if (
        (shape['kind'] == 'strong' and span >= rules['strong_min_range_atr'] * atr)
        or (shape['kind'] == 'rejection' and span >= rules['pin_min_range_atr'] * atr)
        or (shape['kind'] == 'engulfing' and body >= rules['engulf_min_body_atr'] * atr))]
    if not qualified:
        return None
    nonstrong = [shape for shape in qualified if shape['kind'] != 'strong']
    window = candles[i - rules['breakout_bars']:i]
    breakout = max(b.high for b in window) if sign == 1 else min(b.low for b in window)
    high = max(b.high for b in candles[first:i + 1])
    low = min(b.low for b in candles[first:i + 1])
    extreme = low if sign == 1 else high
    setup_type, kind, level, wait = None, None, None, None
    if trend == direction:
        if any(s['kind'] == 'strong' for s in qualified) and sign * (bar.close - breakout) > 0:
            setup_type, kind, level, wait = 'breakout_continuation', 'breakout_hold', breakout, 1
        elif nonstrong:
            support = context['last_low'] if sign == 1 else context['last_high']
            # Preserve the existing trend's last swing extreme through the pullback.
            intact = support is not None and sign * (extreme - support['price']) > 0
            # EMA touch or a retest of the previously broken swing is required.
            old_break = context['last_high'] if sign == 1 else context['last_low']
            near_ema = low - rules['pullback_near_atr'] * atr <= context['fast_ema'] <= high + rules['pullback_near_atr'] * atr
            near_break = bool(old_break and sign * (candles[first - 1].close - old_break['price']) > 0
                              and low - rules['pullback_near_atr'] * atr <= old_break['price'] <= high + rules['pullback_near_atr'] * atr)
            if intact and (near_ema or near_break):
                setup_type, kind = 'pullback_continuation', 'pattern_break'
                level, wait = (high if sign == 1 else low), rules['followthrough_bars']
    elif nonstrong:
        pivot = context['last_high'] if sign == 1 else context['last_low']
        if pivot:
            setup_type, kind, level, wait = 'reversal', 'structure_break', pivot['price'], rules['structure_bars']
            qualified = nonstrong
    if setup_type is None:
        return None
    names = sorted({shape['name'] for shape in qualified})
    # Classification can change when a rolling history window is re-seeded.
    # The anchor is still the same grouped setup; persistence must advance its
    # original frozen evidence instead of creating a second classified copy.
    identity = [rules['version'], source, symbol, timeframe, direction, bar.start]
    setup_id = hashlib.sha256(json.dumps(identity, separators=(',', ':')).encode()).hexdigest()
    return dict(
        strategy=STRATEGY, version=rules['version'], source=source, symbol=symbol,
        timeframe=timeframe, direction=direction, setup_type=setup_type,
        setup_id=setup_id, pattern_names=names, pattern_name=' + '.join(names),
        pattern_candles=i - first + 1, pattern_at=candles[first].start,
        candle_at=bar.start, pattern_closed_at=bar.end,
        open=bar.open, high=bar.high, low=bar.low, close=bar.close,
        pattern_high=high, pattern_low=low, atr=atr, context=context,
        confirmation_kind=kind, confirmation_level=level, invalidation_level=extreme,
        followthrough_level=high if sign == 1 else low,
        expires_after_bars=wait, rules=dict(rules),
        higher_timeframe_context=dict(timeframe='4h' if timeframe == '1h' else 'daily', trend='unavailable'),
    )


def _event(setup, stage, bar, reason=None, followthrough_at=None):
    event = dict(setup, stage=stage, status=stage, event_at=bar.end,
                 confirmed_at=bar.end, event_close=bar.close,
                 confirmation_at=bar.end if stage == 'confirmed' else None,
                 followthrough_at=followthrough_at)
    event['event_id'] = hashlib.sha256((setup['setup_id'] + ':' + stage).encode()).hexdigest()
    if reason:
        event['reason'] = reason
    return event


def advance(setup, following_candles):
    """Resolve a persisted candidate using its frozen evidence, without refitting.

    The caller supplies every completed candle after ``pattern_closed_at`` in
    order (earlier history is harmless). Rolling provider windows must not
    replace the original ATR, pivots, levels, or expiration window. None means
    the setup is still pending, or the supplied candle sequence is invalid.
    """
    from types import SimpleNamespace

    if not _valid(following_candles):
        return None
    sign = 1 if setup['direction'] == 'bullish' else -1
    if setup['setup_type'] == 'reversal' and sign * (setup['close'] - setup['confirmation_level']) > 0:
        return _event(setup, 'confirmed', SimpleNamespace(
            end=setup['pattern_closed_at'], close=setup['close']))
    following = [bar for bar in following_candles if bar.start >= setup['pattern_closed_at']]
    followthrough_at = None
    for elapsed, bar in enumerate(following[:setup['expires_after_bars']], 1):
        invalid = bar.low < setup['invalidation_level'] if sign == 1 else bar.high > setup['invalidation_level']
        if invalid:
            return _event(setup, 'invalidated', bar, 'Pattern extreme breached', followthrough_at)
        if followthrough_at is None and sign * (bar.close - setup['followthrough_level']) > 0:
            followthrough_at = bar.end
        if sign * (bar.close - setup['confirmation_level']) > 0:
            return _event(setup, 'confirmed', bar, followthrough_at=followthrough_at)
        if elapsed == setup['expires_after_bars']:
            return _event(setup, 'expired', bar, 'Confirmation window elapsed', followthrough_at)
    return None


def detect(candles, rules, source, symbol, timeframe):
    if timeframe not in rules['timeframes'] or len(candles) < minimum_history(rules) or not _valid(candles):
        return []
    features = _features(candles, rules)
    events, active = [], []
    for i in range(minimum_history(rules) - 1, len(candles)):
        bar = candles[i]
        remaining = []
        for created, setup in active:
            terminal = advance(setup, candles[created + 1:i + 1])
            if terminal is not None:
                events.append(terminal)
            else:
                remaining.append((created, setup))
        active = remaining
        shapes = _shapes(candles, i, features, rules)
        for direction in ('bullish', 'bearish'):
            same_direction = [shape for shape in shapes if shape['direction'] == direction]
            if not same_direction:
                continue
            setup = _setup(candles, i, same_direction, features, rules, source, symbol, timeframe)
            if setup is None:
                continue
            events.append(_event(setup, 'candidate', bar))
            terminal = advance(setup, [])
            if terminal is not None:
                events.append(terminal)
            else:
                active.append((i, setup))
    return events


def initialize(db):
    import sys
    from candle_strategy import initialize as initialize_strategy
    return initialize_strategy(db, sys.modules[__name__])


def scan(store, asset, timeframe, candles, rules, now, selection_start=None, catchup=False):
    if timeframe not in rules['timeframes']:
        return dict(status='disabled', reason='Candle Patterns uses 1h and 4h candles')
    if not _valid(candles):
        return dict(status='unavailable', reason='Invalid, overlapping or unordered candle history')
    candles = [bar for bar in candles if bar.end <= now]
    import sys
    from candle_strategy import scan as scan_strategy
    return scan_strategy(store, asset, timeframe, candles, rules, now, selection_start, catchup, engine=sys.modules[__name__])


def view(store, page=0, page_size=50):
    import sys
    from candle_strategy import view as view_strategy
    return view_strategy(store, page, page_size, engine=sys.modules[__name__])


def message(signal):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    def stamp(value):
        return datetime.fromtimestamp(value / 1000, ZoneInfo('Asia/Jerusalem')).strftime('%d %b %Y at %H:%M (Israel time)')

    reversal = signal['setup_type'] == 'reversal'
    stage = signal['stage']
    title = 'REVERSAL SETUP' if reversal else 'TREND CONTINUATION'
    status = 'STRUCTURE BREAK CONFIRMED' if reversal and stage == 'confirmed' else stage.upper()
    level = signal['confirmation_level']
    direction = signal['direction']
    above = 'above' if direction == 'bullish' else 'below'
    pivot = 'prior lower high' if direction == 'bullish' else 'prior higher low'
    target = pivot if reversal else 'breakout level' if signal['confirmation_kind'] == 'breakout_hold' else 'pattern high' if direction == 'bullish' else 'pattern low'
    context = signal['context']['trend']
    explanation = (f'Previous {signal["timeframe"]} {"downtrend" if context == "bearish" else "uptrend"}' if reversal else
                   f'{"Pullback within" if signal["setup_type"] == "pullback_continuation" else "Breakout with"} an established {signal["timeframe"]} {"uptrend" if context == "bullish" else "downtrend"}')
    evidence = (f'Confirmation: Closed {above} {target} at {level:g}' if stage == 'confirmed'
                else f'Awaiting: Close {above} {target} at {level:g}' if stage == 'candidate'
                else f'Reason: {signal.get("reason", stage)}')
    higher = signal.get('higher_timeframe_context') or {}
    higher_text = f'{higher.get("timeframe", "Higher timeframe")} trend: {higher.get("trend", "unavailable").capitalize()}'
    confirmation = f'\nConfirmed: {stamp(signal["confirmation_at"])}' if signal.get('confirmation_at') else ''
    count = signal['pattern_candles']
    return (f'{direction.upper()} {title} — {status}\n'
            f'Pattern: {signal["pattern_name"]} · {count} candle{"s" if count != 1 else ""}\n'
            f'{signal["symbol"]} · {signal["timeframe"]} · {signal["source"]}\n'
            f'Context: {explanation}\n{evidence}\n'
            f'Invalidation level: {signal["invalidation_level"]:g}\n'
            f'Pattern closed: {stamp(signal["pattern_closed_at"])}{confirmation}\n'
            f'{higher_text}\nSignal only · completed candles')


def evaluate(signals, candles, horizons=(3, 5, 10)):
    """Descriptive forward outcomes from confirmation close; no trade simulation.

    Only complete horizons are reported. Costs/execution and train/test splits
    belong to a separate research run, never to the qualification function.
    """
    by_end = {bar.end: i for i, bar in enumerate(candles)}
    outcomes = []
    for signal in signals:
        if signal['stage'] != 'confirmed' or signal['event_at'] not in by_end:
            continue
        index = by_end[signal['event_at']]
        price = candles[index].close
        sign = 1 if signal['direction'] == 'bullish' else -1
        for horizon in horizons:
            if horizon < 1 or index + horizon >= len(candles):
                continue
            future = candles[index + 1:index + horizon + 1]
            favorable = max(sign * ((b.high if sign == 1 else b.low) - price) for b in future)
            adverse = max(sign * (price - (b.low if sign == 1 else b.high)) for b in future)
            outcomes.append(dict(setup_id=signal['setup_id'], pattern_names=signal['pattern_names'],
                                 setup_type=signal['setup_type'], direction=signal['direction'],
                                 timeframe=signal['timeframe'], horizon=horizon,
                                 directional_return_pct=100 * sign * (future[-1].close / price - 1),
                                 maximum_favorable_pct=100 * max(0, favorable) / price,
                                 maximum_adverse_pct=100 * max(0, adverse) / price,
                                 confirmation_delay_ms=signal['event_at'] - signal['pattern_closed_at']))
    return outcomes
