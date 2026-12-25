"""Run against patched Linux files on PYTHONPATH and a disposable Unix-socket database."""
import ast
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace as NS
from unittest.mock import MagicMock
import psycopg
import companion_scans as policy
import signal_service

root = Path(sys.argv[1]).resolve()
def function(file, name, **extras):
    node = next(n for n in ast.walk(ast.parse((root/file).read_text()))
                if isinstance(n, ast.FunctionDef) and n.name == name)
    env = dict(globals(), companion_scans=policy, **extras)
    exec(compile(ast.Module([node], []), file, 'exec'), env)
    return env[name]

for module in ('signal_volume', 'scanner_control', 'postgres_store', 'telegram_routing',
               'scanner', 'alert_followups', 'near_alerts', 'velotrade_watchlist', 'pinbar_chart'):
    sys.modules[module] = MagicMock()
sys.modules['scanner'].check_candles = lambda bars, now: bars
sys.modules['near_alerts'].annotation.return_value = {}
sys.modules['velotrade_watchlist'].evidence.return_value = {}
sys.modules['pinbar_chart'].snapshot.return_value = []
signal_volume = sys.modules['signal_volume']
import kraken_futures
import managed_assets
sys.modules['kraken_feed'] = NS(validate_feed=kraken_futures.validate)
config = {'assets':[dict(id='ETHUSD', enabled=False)]}
policy.enroll(config, managed_assets.validate_asset)
assert len(config['assets']) == 13 and not config['assets'][0]['enabled']
assert not policy.log_only(dict(provider='kraken',symbol='ETH/USD'))
assert not policy.log_only(dict(provider='kraken',symbol='PF_STRKUSD'))
from datetime import datetime, timezone
targets = function('daily_market_report.py','targets',forex_market_open=lambda _:True,
                   for_timeframe=managed_assets.for_timeframe)
assert not list(targets(config, time.time()))
insert = function('platform_app.py','insert',signal_alert_event=lambda p:'fixture')
scan = function('candle_strategy.py','scan',initialize=MagicMock())
now = int(time.time()*1000)
bars = [NS(start=now-1,end=now)]
db = MagicMock()
store = MagicMock()
store.connect.return_value.__enter__.return_value = db
with psycopg.connect(host=os.environ['PGHOST'], port=54679, dbname='trading_runtime') as pg:
    pg.execute('create temp table signal_stream_clock(id int,value int); insert into signal_stream_clock values(1,0); create temp table signal_events(cursor int,event_id text,signal_id text,published_at bigint,payload jsonb)')
    deliveries = []
    def execute(sql,args=()):
        if 'signal_stream_clock' in sql or 'signal_events' in sql:
            return pg.execute(sql,args)
        if 'INSERT INTO signals(' in sql:
            deliveries.append(args[-1])
        if 'notification_queue' in sql:
            deliveries.append('notification')
        return NS(rowcount=1,fetchone=lambda:(now-1,),fetchall=lambda:[('fixture','{"pivot_candle":{}}')])
    db.execute.side_effect = execute
    for asset in config['assets'][1:]:
        source = 'kraken:Kraken:'+asset['symbol']
        item = dict(version='fixture',direction='bullish',confirmed_at=now,candle_at=now-1,
                    source=source,symbol=asset['id'],timeframe='daily')
        insert(store,dict(item,symbol=source,pivot1=1,pivot2=2,signal_status='provisional'),followup_asset=asset)
        combined = function('rsi_pb.py','scan',STRATEGY='rsi-pb',initialize=MagicMock(),
                            minimum_history=lambda _:1,setups=lambda *a:[],next_start=lambda *a:now-1,
                            qualify=lambda *a:item.copy())
        combined(store,asset,'daily',bars,{'version':'fixture'},now)
        for kind in policy.STRATEGIES[1:]:
            if kind=='rsi-pb':continue
            engine=NS(STRATEGY=kind,TABLE_PREFIX='fixture',minimum_history=lambda _:1,
                      detect=lambda *a:[item.copy()],message=lambda _: 'fixture')
            scan(store,asset,'daily',bars,{'version':'fixture'},now,engine=engine)
    assert deliveries == ['cancelled']*12
    sys.modules['alert_followups'].register.assert_not_called()
    sys.modules['telegram_routing'].remember.assert_not_called()
    pg.execute("INSERT INTO brain_numeric.decisions(signal_id,score,policy) SELECT signal_id,5,jsonb_build_object('version','test') FROM signal_events")
    script = (root/'companion_history.py').read_text()
    query = script.split('regular=db.execute("""')[1].split('"""')[0]
    rows = pg.execute(query,(now-1000,list(policy.SOURCES),now-1000)).fetchall()
    assert len(rows)==72 and {row[3] for row in rows}==set(policy.STRATEGIES)
    raw=dict(assets=[[s,policy.STRATEGIES,True,True] for s in policy.SYMBOLS],
             regular=rows,groups=[],routes=[],direct=[],tracks=[],volume=[])
    subprocess.run(['node','-e',"""
const log=require(process.argv[1]), raw=JSON.parse(require('fs').readFileSync(0,'utf8'));
const r=log.report(raw,{}, {}, {}, 'fixture');
if(r.rows.length!==72||r.assets.length!==12||r.rows.some(x=>x.source!=='Scanner'||x.status!=='—')
 ||r.assets.some(a=>a.strategies.length!==6))process.exit(1);
""",str(root/'signal-log.cjs')],input=json.dumps(raw),text=True,check=True)
    control=dict(asset,symbol='PF_STRKUSD',id='STRKUSD',companion_log_only=False)
    insert(store,dict(item,symbol='kraken:Kraken:PF_STRKUSD',pivot1=1,pivot2=2,signal_status='provisional'),followup_asset=control)
    assert deliveries[-1]=='pending'
    sys.modules['alert_followups'].register.assert_called_once()
    assert len(list(targets({'assets':[control]},time.time())))==1
    print('72 scanner observations, zero Telegram deliveries, STRK control passed')
