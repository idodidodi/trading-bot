"""Plan historical price reads. The browser remains authoritative for results."""
from bisect import bisect_left
from collections import defaultdict
import math

MINUTE = 60_000
FRAMES = (("4h", 240), ("1h", 60), ("30m", 30), ("15m", 15), ("5m", 5), ("1m", 1))


def valid(row):
    start, end, o, h, l, c = row
    return (end > start and all(isinstance(v, (int, float)) and math.isfinite(v) and v > 0
                                for v in (o, h, l, c)) and l <= min(o, c) and max(o, c) <= h)


def subdivision(parent, lower):
    start, end, o, h, l, c = parent
    for frame, minutes in FRAMES:
        step = minutes * MINUTE
        if step >= end - start or (end - start) % step or frame not in lower:
            continue
        rows = lower[frame]
        pos = bisect_left(rows, start, key=lambda b: b[0])
        count = (end - start) // step
        bars = rows[pos:pos + count]
        if len(bars) != count or any(not valid(b) or b[0] != start + i * step or
                                     b[1] != b[0] + step for i, b in enumerate(bars)):
            continue
        if (bars[0][2], max(b[3] for b in bars), min(b[4] for b in bars), bars[-1][5]) == (o, h, l, c):
            return bars
    return None


def disputed(signal, candles, lower):
    """Find the first interval where high-first and low-first paths diverge."""
    at = signal["at"]
    entry = next((b[5] for b in candles if b[1] == at), None)
    if not entry or entry <= 0:
        return None
    side = 1 if signal["direction"] in ("bullish", "buy") else -1
    initial = entry * (1000 - side * 5) / 1000
    target = entry * (100 + side) / 100

    def path(best, prices):
        for price in prices:
            trailing = side * (best - target) >= 0
            stop = best * (1000 - side * 5) / 1000 if trailing else initial
            if side * (price - stop) <= 0:
                return best, stop
            if side * (price - best) > 0:
                best = price
        return best, None

    pending = [b for b in reversed(candles) if b[0] >= at]
    best = entry
    while pending:
        bar = pending.pop()
        if not valid(bar):
            return None
        start, end, o, h, l, c = bar
        next_best, first = path(best, (o, h, l, c))
        _, second = path(best, (o, l, h, c))
        if first != second:
            if end - start <= MINUTE:
                return None
            children = subdivision(bar, lower)
            if not children:
                return start, end
            pending.extend(reversed(children))
        elif first is not None:
            return None
        else:
            best = next_best
    return None


def windows(data):
    grouped = defaultdict(set)
    for group in data["groups"]:
        for s in group["signals"]:
            span = disputed(s, data["candles"][s["series"]], data["lower"].get(s["feedKey"], {}))
            if span:
                grouped[s["feedKey"]].add(span)
    return grouped
