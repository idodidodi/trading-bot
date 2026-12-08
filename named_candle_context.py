"""Causal structure/geometry helpers isolated from existing strategy engines."""
import math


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
