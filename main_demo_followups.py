"""Opt-in, private Kraken follow-ups for the main demo. No notification interface."""
import json
import math
import os
import sys
import threading
import time
import urllib.request

from alert_followups import cancellation

SYMBOLS = ('PF_WLFIUSD', 'PF_ICPUSD', 'PF_TAOUSD')
STEP = 300_000
HISTORY = 6000


def history(symbol, end, previous=()):
    if symbol not in SYMBOLS:
        raise ValueError('unsupported market')
    from family_strategies.candles import Candle
    count = HISTORY if not previous else min(HISTORY, max(3, (end-previous[-1].end)//STEP+1))
    url = (f'https://futures.kraken.com/api/charts/v1/trade/{symbol}/5m'
           f'?count={count}&to={(end-STEP)//1000}')
    with urllib.request.urlopen(url, timeout=12) as response:
        rows = json.load(response)['candles']
    bars = {b.start: b for b in previous}
    seen = set()
    for row in rows:
        start = row['time']
        if type(start) is not int or start % STEP or start in seen or start >= end:
            raise ValueError('bad Kraken time')
        seen.add(start)
        o,h,l,c,v = (float(row[k]) for k in ('open','high','low','close','volume'))
        if not (all(map(math.isfinite,(o,h,l,c,v))) and 0 < l <= min(o,c) <= max(o,c) <= h and v >= 0):
            raise ValueError('invalid candle')
        bars[start] = Candle(start,start+STEP,o,h,l,c)
    if end-STEP not in seen:
        raise ValueError('latest close missing')
    return [bars[t] for t in range(end-HISTORY*STEP,end,STEP)]


def aggregate(bars, n):
    from family_strategies.candles import Candle
    result = []
    for i in range((-bars[0].start//STEP) % n, len(bars)-n+1, n):
        block = bars[i:i+n]
        result.append(Candle(block[0].start,block[-1].end,block[0].open,
                             max(b.high for b in block),min(b.low for b in block),block[-1].close))
    return result


def evaluate(symbol, bars, cursor, watches):
    from family_strategies import pin_bars, rsi, rules
    profile = rules.load_rsi_rules() | {'rsi_period':3}
    def divergences(series, frame):
        return {(s['confirmed_at'],s['direction']) for s in
                rsi.detect(series,profile,symbol,frame,provisional=True)}
    parents = {}
    for n,frame in ((12,'1h'),(48,'4h')):
        if bars[-1].end//(STEP*n) == cursor//(STEP*n):
            continue
        series = aggregate(bars,n)
        pins = {(s['confirmed_at'],s['direction']) for s in
                pin_bars.detect(series,pin_bars.load_rules(),'kraken',symbol,frame)}
        regular = divergences(series,frame)
        for b in series:
            if b.end <= cursor:
                continue
            for kind,found in (('pin-bars',pins),('rsi',regular)):
                for direction in ('bullish','bearish'):
                    if (b.end,direction) in found:
                        parents.setdefault(b.end,[]).append(dict(kind=kind,direction=direction,
                            payload=dict(parent_at=b.end,frame=frame,reference=b.close,low=b.low,high=b.high)))
    # Keep ample warmup on recovery. No parent can trigger on its own close.
    pending = [b for b in bars if b.end>cursor]
    hits = divergences(bars[-(len(pending)+500):],'5m') if watches or parents else set()
    return advance(pending,watches,parents,hits)


def advance(pending,watches,parents,hits):
    events = {}
    for b in pending:
        active = []
        for w in watches:
            if cancellation(w,b):
                continue
            key = (b.end,w['direction'])
            if key in hits:
                events.setdefault(key,[]).append(w)
            else:
                active.append(w)
        watches = active + parents.get(b.end,[])
    return watches,events


def persist(db,symbol,since,end,bars,now):
    # Recheck activation under lock after the network request.
    row = db.execute('SELECT since_ms FROM main_demo_routes WHERE symbol=%s AND enabled',
                     (symbol,)).fetchone()
    if not row or row[0]!=since:
        return
    db.execute('SELECT pg_advisory_xact_lock(hashtext(%s))',('main-demo:'+symbol,))
    state = db.execute('SELECT cursor_ms,watches FROM main_demo_state WHERE symbol=%s AND since_ms=%s',
                       (symbol,since)).fetchone()
    cursor,watches = state or (end,[])
    if state and cursor>=end:
        return
    if cursor < bars[0].start+4800*STEP:
        # Never bridge a long outage with unobserved crossings.
        cursor,watches = end,[]
    if cursor<end:
        watches,events = evaluate(symbol,bars,cursor,watches)
        for (t,direction),matches in events.items():
            if since<t<=now and now-t<=600000:
                db.execute('''INSERT INTO main_demo_events(symbol,since_ms,close_ms,direction,kind,parents)
                    VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING''',
                    (symbol,since,t,direction,matches[0]['kind'],json.dumps(matches)))
    db.execute('''INSERT INTO main_demo_state(symbol,since_ms,cursor_ms,watches) VALUES (%s,%s,%s,%s)
        ON CONFLICT(symbol) DO UPDATE SET since_ms=excluded.since_ms,cursor_ms=excluded.cursor_ms,
        watches=excluded.watches''',(symbol,since,end,json.dumps(watches)))


def worker(store,finished,stop):
    from postgres_store import WorkerOwned
    cache = {}
    while not finished.is_set() and not stop.is_set():
        end = (int(time.time()*1000)-5000)//STEP*STEP
        retry = False
        try:
            with store.connect() as db:
                routes = db.execute('SELECT symbol,since_ms FROM main_demo_routes WHERE enabled').fetchall()
            for symbol,since in routes:
                if finished.is_set() or stop.is_set():
                    return
                try:
                    key = (symbol,since)
                    previous = cache.get(key,[])
                    if previous and previous[-1].end==end:
                        continue
                    bars = history(symbol,end,previous)
                    if finished.is_set() or stop.is_set():
                        return
                    with store.connect() as db:
                        persist(db,symbol,since,end,bars,int(time.time()*1000))
                    cache[key] = bars
                except WorkerOwned:
                    return
                except Exception as exc:
                    retry = True
                    print('Main demo follow-up unavailable',symbol,type(exc).__name__,file=sys.stderr,flush=True)
            cache = {k:v for k,v in cache.items() if k in routes}
        except WorkerOwned:
            return
        except Exception as exc:
            retry = True
            print('Main demo routes unavailable',type(exc).__name__,file=sys.stderr,flush=True)
        finished.wait(20 if retry else max(1,(end+STEP)/1000+5-time.time()))


def start(store,finished,stop):
    if os.getenv('MAIN_DEMO_FOLLOWUPS')=='1':
        threading.Thread(name='main-demo-followups',target=worker,
                         args=(store,finished,stop),daemon=True).start()


def export(db):
    rows = db.execute("""SELECT e.symbol,e.close_ms,e.direction,e.kind,e.parents,e.since_ms
        FROM main_demo_events e JOIN main_demo_routes r USING(symbol,since_ms)
        WHERE r.enabled AND e.close_ms>r.since_ms AND
        e.close_ms BETWEEN extract(epoch from now())*1000-600000 AND extract(epoch from now())*1000
        ORDER BY e.close_ms,e.symbol LIMIT 20""").fetchall()
    return [dict(zip(('source','occurredAt','direction','kind','parents','since'),row)) for row in rows]


if __name__=='__main__':
    import psycopg
    with psycopg.connect('dbname=trading_runtime',options='-c search_path=bot_runtime,pg_catalog '
                         '-c default_transaction_read_only=on -c statement_timeout=5000') as conn:
        print(json.dumps(export(conn)))
