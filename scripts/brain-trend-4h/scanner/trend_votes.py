"""Frozen directional inputs from closed Kraken four-hour bars."""
from math import fsum, isfinite

FRAME = 14_400_000
METHOD = 'sma8-21-rsi14-dm14-v1'


def public_fields(votes):
    """Only the indicator measurements belong in the shared event."""
    keys = ('method', 'as_of', 'history', 'sma8', 'sma21', 'rsi14', 'plus_di14', 'minus_di14')
    return {k: votes[k] for k in keys if k in votes}


def snapshot(candles, signal):
    """Use the contiguous prefix ending at the pin. Ignore later bars on catch-up."""
    end = signal['confirmed_at']
    source = signal.get('source')
    if (signal.get('version') != 'trend-pin-bars-v4' or signal.get('setup') != 'trend_pullback'
            or signal.get('timeframe') != '4h'
            or not isinstance(source, str) or not source.startswith('kraken:Kraken:')
            or not source.split(':', 2)[2].strip()
            or signal['candle_at'] != end - FRAME):
        return None
    bars = []
    expected = end
    for bar in reversed(candles):
        if bar.end > end:
            continue
        if bar.end != expected or bar.start != expected - FRAME:
            break
        if not all(isfinite(v) and v > 0 for v in (bar.close, bar.high, bar.low)):
            return None
        if not bar.low <= bar.close <= bar.high:
            return None
        bars.append(bar)
        expected = bar.start
    if len(bars) < 21 or bars[0].close != signal['close']:
        return None

    # Match adjust=False with alpha 1/14 and seed from the first change.
    bars.reverse()
    gain = movement = plus = minus = true_range = 0.0
    for i, (a, b) in enumerate(zip(bars, bars[1:])):
        change = b.close - a.close
        up, down = b.high - a.high, a.low - b.low
        weight = 1.0 if i == 0 else 1 / 14
        span = max(b.high, a.close) - min(b.low, a.close)
        true_range += weight * (span - true_range)
        gain += weight * (max(change, 0) - gain)
        movement += weight * (abs(change) - movement)
        plus += weight * ((up if up > max(down, 0) else 0) - plus)
        minus += weight * ((down if down > max(up, 0) else 0) - minus)
    if not movement or not true_range:
        return None

    return dict(method=METHOD, as_of=end, history=len(bars),
                sma8=fsum(b.close for b in bars[-8:]) / 8,
                sma21=fsum(b.close for b in bars[-21:]) / 21,
                rsi14=100 * (gain / movement),
                plus_di14=100 * (plus / true_range),
                minus_di14=100 * (minus / true_range))
