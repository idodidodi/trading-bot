"""Only synthetic data in a fresh socket-only PostgreSQL instance."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor

import psycopg
from psycopg.types.json import Jsonb
from brain import delivery as d
from brain import companion_feed as feed


def exercise(db,env):
    os.environ.update(PGHOST=env['PGHOST'],PGPORT=env['PGPORT'])
    db.execute(Path(__file__).with_name('delivery.sql').read_text())
    db.execute("""CREATE SCHEMA bot_runtime; CREATE SCHEMA brain_numeric;
        SET search_path TO bot_runtime,pg_catalog;
        CREATE TABLE brain_numeric.decisions(signal_id text,feed text,timeframe text,strategy text,direction text,score int,
            event_cursor bigint,occurred_at bigint,policy jsonb);
        CREATE TABLE brain_numeric.invalidations(signal_id text,event_cursor bigint);
        CREATE TABLE signal_events(cursor bigint,signal_id text,payload jsonb,published_at bigint);
        CREATE TABLE strk_volume_signals(id text,status text,payload jsonb,created_at timestamptz default now());
        CREATE TABLE main_demo_routes(symbol text,since_ms bigint,pb_since_ms bigint,enabled boolean);
        CREATE TABLE main_demo_events(symbol text,since_ms bigint,close_ms bigint,direction text,kind text,parents jsonb);
        CREATE TABLE main_demo_pb_events(symbol text,since_ms bigint,close_ms bigint,direction text,parents jsonb,strategy text);
        CREATE TABLE activity_log(event text,occurred double precision,details text);
        CREATE TABLE telegram_delivery(id text,accepted int,outcome text,message_id int);
        CREATE TABLE notification_queue(id text, text text);
        CREATE TABLE alert_followup_routes(kind text,chat text,enabled bool);
        CREATE TABLE alert_followup_tracks(id text,kind text,source text,direction text,payload jsonb,chat text,cursor_at bigint,event text,status text,reason text);
        CREATE TABLE managed_config(payload jsonb, revision int,applied_revision int);
        CREATE TABLE main_demo_state(symbol text,since_ms bigint,cursor_ms bigint);
        """)
    now=int(time.time()*1000)
    t=now-516000
    for i,sym in enumerate(('PF_ADAUSD','PF_ONDOUSD'),1):
        db.execute("INSERT INTO main_demo_routes VALUES(%s,1,2,true)",(sym,))
        p=dict(frame='1h',parent_at=t-3600000,pin_at=t,close=2)
        db.execute("INSERT INTO main_demo_pb_events VALUES(%s,2,%s,'bullish',%s,'rsi-pb')",
                   (sym,t,Jsonb([dict(kind='rsi-pb',direction='bullish',payload=p)])))
        assert not feed.run('direct',5)
    for i,sym in enumerate(('PF_ADAUSD','PF_ONDOUSD'),1):
        db.execute("INSERT INTO signal_events VALUES(%s,%s,%s,%s)",(i,sym,Jsonb(dict(
            signal_id=sym,instrument=dict(source='kraken:Kraken:'+sym),occurred_at=t,
            strategy='rsi-pb',timeframe='1h',direction='bullish',origin='live',kind='detected',evidence=dict(close=2))),now))
        db.execute("""INSERT INTO brain_numeric.decisions VALUES(%s,%s,'1h','rsi-pb','bullish',5,%s,%s,'{"version":"v5"}')""",
                   (sym,'kraken:Kraken:'+sym,i,t))
    assert not feed.run('direct',6)
    db.execute("UPDATE brain_numeric.decisions SET policy='{\"version\":\"pending-v5\"}'")
    assert not feed.run('direct',5)
    db.execute("UPDATE brain_numeric.decisions SET policy='{\"version\":\"v5\"}'")
    rows=feed.run('direct',5)
    assert len(rows)==2 and rows==feed.run('direct',5)
    assert not list(feed.direct(db,5,t+600001))
    assert len(list(feed.direct(db,5,t+600000)))==2
    signals=[s for _,s,_ in d.normalize('direct',rows)]
    for s,r in zip(signals,rows):
        s['approval']=r['approval']
    s=signals[0]
    with d.connect() as ledger:
        assert d.verify(ledger,s,5)['error']=='missing receipt'
        d.receipt(ledger,[r['approval']['id'] for r in rows])
        assert d.verify(ledger,s,5)['scores'][0]['score']==5
        for altered in [dict(s,approval=None),dict(s,approval=rows[1]['approval']),dict(s,direction='bearish'),
                        dict(s,occurredAt=t+1),dict(s,strategy='rsi'),dict(s,parent={}),dict(s,parents=[])]:
            assert d.verify(ledger,altered,5,True).get('error')
        assert d.verify(ledger,s,6,True)['error']=='threshold changed'
    def consume(_):
        with d.connect() as ledger:
            return d.verify(ledger,s,5,True)
    with ThreadPoolExecutor(2) as pool:
        assert sum('approval' in v for v in pool.map(consume,range(2)))==1
    assert consume(0)['error']=='already used'
    assert len(feed.run('direct',5))==1
    with d.connect() as ledger:
        ledger.execute('UPDATE approvals SET expires_ms=0 WHERE consumed_at IS NULL')
        assert d.verify(ledger,signals[1],5,True)['error']=='expired'
    db.execute("""INSERT INTO alert_followup_routes VALUES('rsi','group',true);
        INSERT INTO brain_numeric.decisions VALUES('r','kraken:Kraken:PF_DOTUSD','1h','rsi','bullish',5,3,50,'{"version":"v5"}');
        INSERT INTO signal_events VALUES(3,'r','{"origin":"live","kind":"detected","evidence":{"price2":2}}',0),
        (4,'r','{"origin":"live","kind":"invalidated","evidence":{"lifecycle":"pivot_invalidated"}}',0);
        INSERT INTO brain_numeric.invalidations VALUES('r',4);""")
    db.execute("""INSERT INTO alert_followup_tracks VALUES('track','rsi','kraken:Kraken:PF_DOTUSD','bullish',
        '{"asset":{"provider":"kraken","symbol":"PF_DOTUSD"},"reference":2,"parent_at":50,"timeframe":"1h"}','group',%s,'g','triggered')""",(now,))
    assert not feed.run('group',5)
    db.execute("""INSERT INTO activity_log VALUES ('telegram-delivered',0,'{"event_id":"notification:g","chat_id":"group"}')""")
    group=feed.run('group',5)
    assert len(group)==1
    with d.connect() as ledger:
        d.receipt(ledger,[group[0]['approval']['id']])
        g=next(d.normalize('group',group))[1]
        assert d.verify(ledger,g,5)['scores'][0]['id']=='r'
        db.execute("UPDATE signal_events SET payload=payload-'evidence'::text WHERE cursor=4")
        assert d.verify(ledger,g,5,True)['error']=='decision changed'
    db.execute("""INSERT INTO activity_log VALUES ('telegram-delivered',extract(epoch from now())-490,
        '{"event_id":"v","chat_id":"-5420465324","message_id":"1","delivery_id":"d"}');
        INSERT INTO telegram_delivery VALUES('d',1,'sent',1)""")
    sec=now//1000
    db.execute("""INSERT INTO strk_volume_signals VALUES('v','sent',%s,now()-interval '490 seconds')""",
        (Jsonb(dict(strategy='strk-volume-v1',side='long',source='PF_STRKUSD',checkpoint=sec-490,expires_at=sec+110)),))
    vol=feed.run('volume',5)
    assert len(vol)==1
    with d.connect() as ledger:
        d.receipt(ledger,[vol[0]['approval']['id']])
        assert d.verify(ledger,vol[0],5,True)['scores'][0]['score']==5
    db.execute("""INSERT INTO managed_config VALUES('{"assets":[{"symbol":"PF_ADAUSD","provider":"kraken","enabled":true,"companion_log_only":true}]}',1,1)""")
    from brain.companion_history import history
    h=history()
    assert len(h['regular'])==1 and h['regular'][0][-1]==5
    with d.connect() as ledger:
        d.observations(ledger,['PF_ADAUSD'],True)
        assert ledger.execute('SELECT count(*) FROM observations WHERE received_at IS NOT NULL').fetchone()==(1,)
    for day in range(1,5):
        subprocess.run(['psql','-Xq','-v','ON_ERROR_STOP=1','-v',f'day={day}','-d','trading_runtime',
                        '-f',str(Path(__file__).with_name('source_audit.sql'))],
                       env=env,stdout=subprocess.DEVNULL,check=True)
    if len(sys.argv)>1:
        subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('verify_coverage.py')),sys.argv[1]],
                       env=dict(env,PYTHONPATH=os.path.abspath(sys.argv[1])),check=True)
    print('OK: late ADA/ONDO, score gating, expiry, forgery, concurrent replay, RSI lifecycle, groups, STRK, observations')
with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
    data=tmp+'/pg'
    env=dict(os.environ,PGHOST=tmp,PGPORT='54679')
    subprocess.run(['initdb','-D',data,'-A','trust','--no-locale','-E','UTF8'],check=True,stdout=subprocess.DEVNULL)
    subprocess.run(['pg_ctl','-D',data,'-l',tmp+'/log','-o',f"-k {tmp} -p 54679 -c listen_addresses=''",'-w','start'],check=True)
    try:
        subprocess.run(['createdb','trading_runtime'],env=env,check=True)
        with psycopg.connect(host=tmp,port=54679,dbname='trading_runtime',autocommit=True) as db:
            exercise(db,env)
    finally:
        subprocess.run(['pg_ctl','-D',data,'-m','fast','-w','stop'],check=True)
