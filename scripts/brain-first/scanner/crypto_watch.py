"""Closed five-minute Kraken bars only. Do not move the boundary after enrollment."""
from decimal import Decimal

STEP = 300_000
PERIOD = 14
WARMUP = 140
D = lambda n: Decimal(str(n))


def freeze(payload, bars):
    if 'atr5' in payload:
        return True
    end = payload['parent_at']
    window = [b for b in bars if b.end <= end][-WARMUP-1:]
    if len(window) <= PERIOD or window[-1].end != end:
        return False
    ranges = []
    for prior, bar in zip(window, window[1:]):
        if prior.end != bar.start or bar.end-bar.start != STEP or prior.end-prior.start != STEP:
            return False
        ranges.append(max(D(bar.high), D(prior.close))-min(D(bar.low), D(prior.close)))
    atr = sum(ranges[:PERIOD])/PERIOD
    for tr in ranges[PERIOD:]:
        atr = (atr*(PERIOD-1)+tr)/PERIOD
    if not atr.is_finite() or atr <= 0:
        return False
    payload['atr5'] = str(atr)
    return True


def outcome(track, bar):
    p = track['payload']
    ref, atr = D(p['reference']), D(p['atr5'])
    if not (ref.is_finite() and atr.is_finite() and ref > 0 and atr > 0):
        raise ValueError('Invalid ATR boundary')
    long = track['direction']=='bullish'
    low, high = D(bar.low), D(bar.high)
    if (low <= ref-atr if long else high >= ref+atr):
        return 'cancel'
    if (high >= ref*D('1.005') if long else low <= ref*D('0.995')):
        return 'favorable'
    return 'wait'
