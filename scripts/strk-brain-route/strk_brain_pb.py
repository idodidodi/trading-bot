"""Append only fresh live STRK RSI + PB detections to the existing Brain candidate feed."""
from pathlib import Path
import math
import time

SYMBOL = 'PF_STRKUSD'
FEED = 'kraken:Kraken:'+SYMBOL


def candidates(db, since, now):
    if not 0 < since < now:
        return []
    signals=db.execute("""SELECT DISTINCT ON (signal_id) signal_id,payload FROM bot_runtime.signal_events
        WHERE published_at >= %s AND payload->>'origin'='live' AND payload->>'kind'='detected'
        AND payload->>'strategy'='rsi-pb' AND payload#>>'{instrument,source}'=%s
        AND payload->>'timeframe' IN ('1h','4h') ORDER BY signal_id,cursor""",
        (max(since,now-600000),FEED)).fetchall()
    groups={}
    for signal_id, event in signals:
        p=event.get('evidence') or {}
        frame=event['timeframe']
        period={'1h':3600000,'4h':14400000}.get(frame)
        side=event.get('direction')
        t=event.get('occurred_at')
        if (not signal_id or not period or type(t) is not int or t%period or not 0<=now-t<600000
                or t-period<=since or p.get('pivot_closed_at')!=t-period or p.get('confirmed_at')!=t
                or p.get('source')!=FEED or p.get('market')!='crypto' or p.get('timeframe')!=frame
                or side not in ('bullish','bearish') or side!=p.get('direction')):
            continue
        pivot=p.get('pivot_candle') or {}
        values=[p.get(k) for k in ('open','high','low','close')]+[pivot.get('close')]
        if pivot.get('end')!=t-period or not all(type(x) in (int,float) and math.isfinite(x) and x>0 for x in values):
            continue
        o,h,l,c,reference=values
        lower,upper=min(o,c)-l,h-max(o,c)
        if min(lower,upper)<0 or max(lower,upper)<=2*abs(o-c) or min(lower,upper)>.66*max(lower,upper):
            continue
        shape='bullish' if lower>upper else 'bearish'
        payload=dict(frame=frame,parent_at=t-period,pin_at=t,open=o,high=h,low=l,close=c,
                     reference=reference,pinbar_direction=shape,
                     pinbar_relation='same' if side==shape else 'opposite')
        groups.setdefault((t,side),[]).append(dict(kind='rsi-pb',direction=side,payload=payload))
    return [dict(source=SYMBOL,occurredAt=t,direction=side,kind='rsi-pb',strategy='rsi-pb',
                 parents=parents,since=since) for (t,side),parents in groups.items()
            if len({x['payload']['frame'] for x in parents})==len(parents)]


def export_strk(db):
    marker=Path(__file__).with_name('strk-pb-since-ms')
    if not marker.exists():
        return []
    return candidates(db,int(marker.read_text()),time.time_ns()//1000000)
