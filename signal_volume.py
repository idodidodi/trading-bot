"""Optional, point-in-time volume evidence. Detector inputs remain six-field OHLC."""
import json
import math
from bisect import bisect_left
from functools import lru_cache

VERSION = 1


def number(value):
    if isinstance(value, bool):
        return None
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    return value if math.isfinite(value) and value >= 0 else None


@lru_cache(maxsize=1)
def _bar_type():
    # Import lazily to support the standalone and shared scanner engines.
    from scanner import Candle

    class VolumeBar(Candle):
        # Neither dataclasses.asdict nor vars (used for immutable price evidence)
        # includes these auxiliary fields.
        __slots__ = ('volume', 'volume_type', 'volume_source')

        # A volume observation does not change the identity of a price bar.
        def __eq__(self, other):
            if not isinstance(other, Candle):
                return NotImplemented
            return (self.start, self.end, self.open, self.high, self.low, self.close) == (
                other.start, other.end, other.open, other.high, other.low, other.close)

        __hash__ = Candle.__hash__

    return VolumeBar


def bar(*prices, volume=None, kind='provider', source=None):
    result = _bar_type()(*prices)
    result.volume = number(volume)
    result.volume_type = kind
    result.volume_source = source
    return result


def indexed(values, index):
    return values[index] if isinstance(values, list) and index < len(values) else None


def aggregate(members):
    """Use exactly the OHLC constituents. Never sum just the available subset."""
    first = members[0]
    kind = getattr(first, 'volume_type', None)
    source = getattr(first, 'volume_source', None)
    valid = all(getattr(b, 'volume', None) is not None and b.volume_type == kind
                and b.volume_source == source for b in members)
    return dict(volume=number(sum(b.volume for b in members)) if valid else None,
                kind=kind, source=source)


def ratio(a, b):
    return number(a/b) if a is not None and b else None


def change(r):
    if r is not None:
        pct = (r-1)*100
        if math.isfinite(pct):
            return pct
    return None


def observation(bars, index, *, partial=False):
    current = bars[index] if index is not None else None
    value = getattr(current, 'volume', None)
    result = dict(start=getattr(current, 'start', None), end=getattr(current, 'end', None),
                  volume=value, volume_type=getattr(current, 'volume_type', None),
                  volume_source=getattr(current, 'volume_source', None),
                  volume_status='partial' if partial else 'available' if value is not None else 'unavailable',
                  volume_avg_20=None, rvol_20=None, volume_percentile_100=None,
                  volume_change_pct=None)
    if partial or current is None:
        return result
    prior = [getattr(b, 'volume', None) if
             (getattr(b, 'volume_type', None), getattr(b, 'volume_source', None)) ==
             (result['volume_type'], result['volume_source']) else None
             for b in bars[max(0, index-100):index]]
    # Kraken series trade continuously. A missing expected interval is
    # insufficient history, even if the preceding observed bars have values.
    if result['volume_source'] in ('kraken:spot','kraken:perpetual'):
        for j in range(index, index-len(prior), -1):
            if bars[j-1].end != bars[j].start:
                prior = prior[len(prior)-(index-j):]
                break
    if prior:
        result['volume_change_pct'] = change(ratio(value, prior[-1]))
    if len(prior) >= 20 and None not in prior[-20:]:
        average = number(sum(prior[-20:])/20)
        result.update(volume_avg_20=average, rvol_20=ratio(value, average))
    if value is not None and len(prior) == 100 and None not in prior:
        result['volume_percentile_100'] = sum(v <= value for v in prior)
    return result


def snapshot(signal, bars, *, partial=False, frozen=None, breakout=False):
    """Bars must be sorted and nonoverlapping. Resolve each role at its own close."""
    cutoff = signal.get('confirmed_at') or signal.get('pivot_closed_at')

    def find(at, attr='end'):
        if at is None or cutoff is None:
            return None
        i = bisect_left(bars, at, key=lambda b: getattr(b, attr))
        if i < len(bars) and getattr(bars[i], attr) == at and bars[i].end <= cutoff:
            return i
        return None

    event = find(cutoff)
    info = dict(version=VERSION, event=observation(bars, event, partial=partial))
    if breakout:
        info['breakout'] = observation(bars, event-1 if event else None)
    if signal.get('pattern_closed_at'):
        info['pattern'] = observation(bars, find(signal['pattern_closed_at']))
    if frozen:
        info.update({k:frozen[k] for k in ('pivot2', 'references') if k in frozen})
    elif signal.get('pivot2') is not None:
        p2 = find(signal['pivot2'], 'start')
        pivot = observation(bars, p2, partial=partial and p2 == event)
        info.update(pivot2=pivot, references=[])
        for ref in signal.get('divergences') or [signal]:
            p1 = observation(bars, find(ref.get('pivot1'), 'start'))
            r = None
            if not partial and (p1['volume_type'], p1['volume_source']) == (pivot['volume_type'], pivot['volume_source']):
                r = ratio(pivot['volume'], p1['volume'])
            info['references'].append(dict(pivot1=ref.get('pivot1'), observation=p1,
                                           p2_p1_ratio=r, change_pct=change(r)))
    return info


def save(db, table, key, signal, info, *, origin='observed'):
    """Append once inside the existing signal transaction, outside hashed evidence."""
    feed = signal.get('source') or signal.get('symbol')
    db.execute('''INSERT INTO signal_volume(signal_table, signal_id, feed, timeframe,
                  event_at, version, origin, attributes) VALUES(%s,%s,%s,%s,%s,%s,%s,%s)
                  ON CONFLICT DO NOTHING''',
               (table, key, feed, signal['timeframe'], signal['confirmed_at'], VERSION,
                origin, json.dumps(info, allow_nan=False)))
