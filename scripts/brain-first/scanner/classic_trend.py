"""Confirmed alternating swings on the signal timeframe, as of the pin close."""


def snapshot(candles, end):
    bars = [b for b in candles if b.end <= end]
    result = dict(method='swing-2-v1', as_of=end, stage='Neutral')
    if not bars or bars[-1].end != end:
        return result
    swings = []
    for i in range(2, len(bars)-2):
        b = bars[i]
        peers = bars[i-2:i] + bars[i+1:i+3]
        high = all(b.high > x.high for x in peers)
        low = all(b.low < x.low for x in peers)
        if high and low:
            swings.clear()  # Unknown intrabar ordering
            continue
        if not (high or low):
            continue
        value = b.high if high else b.low
        if swings and swings[-1][0] == high:
            previous = swings[-1][1]
            if (value < previous if high else value > previous):
                continue
            swings.pop()
        swings.append((high, value, i))
    if len(swings) < 4:
        return result
    last = swings[-4:]
    (_, h1, _), (_, h2, hi) = [s for s in last if s[0]]
    (_, l1, _), (_, l2, lo) = [s for s in last if not s[0]]
    result.update(highs=[h1,h2], lows=[l1,l2], swing_ends=[bars[i].end for _,_,i in last])
    if h2 > h1 and l2 > l1 and all(b.low >= l2 for b in bars[lo+1:]):
        result['stage'] = 'Uptrend'
    if h2 < h1 and l2 < l1 and all(b.high <= h2 for b in bars[hi+1:]):
        result['stage'] = 'Downtrend'
    return result
