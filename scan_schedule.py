"""Durable per-feed deadlines; successful reads wait for another candle close."""
import hashlib
import json
from datetime import datetime, timedelta, timezone
from market_calendar import is_stock, next_market_time, stock_candle_end


def initialize(db):
    db.require_table('scan_schedule')


def identity(asset, timeframe, rules):
    fields={k:asset.get(k) for k in ('id','provider','symbol','exchange','path','max_data_age_seconds','continuous')}
    from market_sessions import VERSION
    fields.update(timeframe=timeframe,skill=rules['skill_hash'],session_version=VERSION,
                  market=asset.get('market'))
    if asset.get('_resume'):fields['demand_resume']=asset['_resume']
    fields['scan_strategies'] = sorted(asset.get('scan_strategies', ['rsi', 'pin-bars']))
    if asset['provider']=='colmex':
        if asset.get('symbol') == 'GER40#':
            fields['candle_timing'] = 'colmex-dax-session-2026-11-27-v1'
        import os
        from pathlib import Path
        path=Path(os.environ.get('COLMEX_TIME_POLICY','/nonexistent'))
        try:fields['time_policy']=hashlib.sha256(path.read_bytes()).hexdigest()
        except OSError:fields['time_policy']='unconfigured'
        history=os.environ.get('COLMEX_HISTORY_DIR')
        if history:
            fields['history_policy']='colmex-terminal-2026-11-06-v1'
            for period in (300,3600):
                path=Path(history)/f"{asset['symbol']}-{period}.json"
                try:fields[f'history_{period}']=hashlib.sha256(path.read_bytes()).hexdigest()
                except OSError:fields[f'history_{period}']='unavailable'
    if asset['provider']=='csv' and asset.get('path'):
        from pathlib import Path
        from platform_app import ROOT
        path=Path(asset['path'].format(asset=asset['id'],timeframe=timeframe))
        if not path.is_absolute():path=ROOT/path
        try:fields['file_revision']=(path.stat().st_mtime_ns,path.stat().st_size)
        except OSError:pass
    return hashlib.sha256(json.dumps(fields,sort_keys=True).encode()).hexdigest()


def saved(store, key, now):
    with store.connect() as db:
        initialize(db)
        row=db.execute('SELECT next_due,payload FROM scan_schedule WHERE key=%s',(key,)).fetchone()
    if row and now<row[0]:
        result = json.loads(row[1]) | dict(check_state='waiting for candle close',next_close_at=row[0],new_signals=0)
        for strategy in ('pin_bars','bb_pin_bars','rsi_pb','candle_patterns'):
            if strategy in result:
                result[strategy]['new_signals'] = 0
        return result
    return None


def next_due(asset, timeframe, raw, candles, now, row):
    from market_sessions import next_request_time
    if row.get('status') == 'market closed' and row.get('next_open_at'):
        return row['next_open_at']
    return next_request_time(asset, _next_due(asset, timeframe, raw, candles, now, row))


def _next_due(asset, timeframe, raw, candles, now, row):
    from scanner import interval_end
    delay=16*60*1000 if asset['provider']=='alpaca' and asset.get('alpaca_feed','sip')=='sip' else 0
    if row['status']=='unavailable' and asset['provider']=='colmex':
        return now+30000
    if row['status']=='unavailable':
        if asset['provider']=='kraken' and timeframe in ('5m','15m','30m'):
            # A one-hour retry can outlive an entire lower-timeframe watch.
            return now+60000
        return next_market_time(asset,now+3600000)
    if asset['provider']=='yahoo' and getattr(raw,'next_close_at',None):
        return max(now+60000, raw.next_close_at)
    candidates=[c.end+delay for c in raw if c.end+delay>now]
    if getattr(raw,'next_close_at',None) and raw.next_close_at+delay>now:
        candidates.append(raw.next_close_at+delay)
    if candidates:
        return min(candidates)
    if candles:
        last=candles[-1]
        start=datetime.fromtimestamp(last.start/1000,timezone.utc)
        for _ in range(2000):
            start=interval_end(start,timeframe)
            if is_stock(asset):
                end=stock_candle_end(start,timeframe)
            else:
                end=interval_end(start,timeframe)
            value=int(end.timestamp()*1000)+delay
            if value>now:
                return next_market_time(asset,value) if timeframe in ('1h','4h','daily') else value
    return next_market_time(asset,now+3600000)


def provider_lag(store,key,row,now,deadline,asset=None):
    from market_sessions import next_request_time
    return next_request_time(asset or {}, _provider_lag(store,key,row,now,deadline,asset))


def _provider_lag(store,key,row,now,deadline,asset=None):
    """A successful response with an unchanged old bar is not a new close."""
    with store.connect() as db:
        previous=db.execute('SELECT next_due,payload FROM scan_schedule WHERE key=%s',(key,)).fetchone()
    if previous and previous[0]<=now and row.get('last_closed_at'):
        old=json.loads(previous[1])
        if old.get('last_closed_at')==row['last_closed_at'] and row['status']!='unavailable':
            if (asset or {}).get('provider')=='kraken' and row['timeframe'] in ('5m','15m','30m'):
                row['data_notes']='; '.join(filter(None,[row.get('data_notes'),'Awaiting the next completed provider candle; retry in one minute']))
                return min(deadline,now+60000)
            row['data_notes']='; '.join(filter(None,[row.get('data_notes'),'Awaiting the next completed provider candle; retry in one hour']))
            return min(deadline,next_market_time(asset or {},now+3600000))
    return deadline


def save(store,key,deadline,row):
    with store.connect() as db:
        initialize(db)
        db.execute('INSERT INTO scan_schedule VALUES(%s,%s,%s) ON CONFLICT(key) DO UPDATE SET next_due=excluded.next_due,payload=excluded.payload',(key,deadline,json.dumps(row)))
