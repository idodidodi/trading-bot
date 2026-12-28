"""Use an empty disposable PostgreSQL database only. All fixtures roll back."""
import json
import os
from pathlib import Path
import psycopg
from crypto_reports import export

with psycopg.connect(dbname='coverage_fixture', host=os.environ['FIXTURE_SOCKET']) as db:
    db.execute('CREATE SCHEMA bot_runtime; CREATE SCHEMA brain_numeric; SET search_path=bot_runtime,pg_catalog')
    migration=(Path(__file__).parent.parent/'signal-aliases/migration.sql').read_text()
    db.execute(migration[migration.index('CREATE TABLE'):migration.index('REVOKE')])
    db.execute("""
      CREATE TABLE activity_log(id bigint,event text,occurred float8,details text);
      CREATE TABLE telegram_delivery(id text,accepted bigint,outcome text,message_id bigint);
      CREATE TABLE signal_events(cursor bigint,signal_id text,payload jsonb);
      CREATE TABLE alert_followup_tracks(id text,event text,source text,kind text,direction text,
        cursor_at bigint,payload jsonb,status text);
      CREATE TABLE brain_numeric.decisions(event_cursor bigint,signal_id text,score int,policy jsonb,
        feed text,direction text,strategy text,timeframe text,occurred_at bigint);
      INSERT INTO signal_events VALUES(1,'parent','{"origin":"live","kind":"detected","instrument":{"source":"exact"},
        "strategy":"rsi","timeframe":"1h","direction":"bullish","occurred_at":1000,"evidence":{"price2":100}}');
      INSERT INTO brain_numeric.decisions VALUES(1,'parent',3,'{"version":"v1"}','exact','bullish','rsi','1h',1000);
      INSERT INTO alert_followup_tracks VALUES('t','child','exact','rsi','bullish',301000,
        '{"timeframe":"1h","parent_at":1000,"parent_event":"original","reference":100,"asset":{"market":"crypto"}}','triggered');
      INSERT INTO signal_aliases(canonical,prefix,parents) VALUES('parent','C-1H','{}'),
        ('follow:child','C-1H','{original}'),('stock','S-1H','{}'),('failed','C-1H','{}');
      INSERT INTO signal_alias_keys VALUES('original','parent'),('copy','parent'),
        ('notification:child','follow:child'),('stock','stock'),('failed','failed');
    """)
    for i,key in enumerate(['original','copy','notification:child','stock','failed','unknown'],1):
        db.execute("INSERT INTO telegram_delivery VALUES(%s,%s,'sent',%s)",(str(i),int(i!=5),i))
        db.execute("INSERT INTO activity_log VALUES(%s,'telegram-delivered',%s,%s)",
                   (i,301+i,json.dumps(dict(delivery_id=str(i),message_id=i,event_id=key))))
    out=export(db,0)
    assert len(out['reports'])==2 and len(out['unclassified'])==1,out
    assert all(r['score']==3 for r in out['reports'])
    assert len(export(db,303000)['reports'])==1
    db.execute("UPDATE brain_numeric.decisions SET feed='wrong'")
    assert all(r['score'] is None for r in export(db,0)['reports'])
    # Force a failure after volume and alias inserts. Verify all writes roll back,
    # then commit the same observation once and check that reprocessing is inert.
    from contextlib import nullcontext
    from types import SimpleNamespace as Obj
    from unittest.mock import patch
    import sys
    import alert_followups as group
    db.execute("""
      ALTER TABLE alert_followup_tracks ADD chat text, ADD reason text, ADD next_check bigint;
      CREATE TABLE alert_followup_routes(kind text,chat text,enabled bool);
      INSERT INTO alert_followup_routes VALUES('rsi','g',true);
      CREATE TABLE signal_volume(signal_table text,signal_id text,feed text,timeframe text,event_at bigint,
          version integer,origin text,attributes jsonb);
      CREATE TABLE notification_queue(id text primary key, text text, CONSTRAINT refused CHECK(false));
      CREATE TABLE telegram_event_routes(event text,market text,strategy text,chat text,general text);
      INSERT INTO alert_followup_tracks(id,source,kind,direction,cursor_at,payload,status,chat)
        VALUES('fresh','exact','rsi','bullish',4500000,
        '{"timeframe":"1h","parent_at":4500000,"parent_open_at":0,"parent_event":"original",
        "reference":100,"asset":{"market":"crypto","id":"STRK"}}','active','g');
    """)
    bars=[Obj(start=i*300000,end=(i+1)*300000,low=99,high=101,close=100) for i in range(16)]
    modules=dict(scanner=Obj(minimum_history=lambda _:100,detect=None),
                 telegram_routing=Obj(market_group=lambda m:m))
    def process():
        with db.transaction(),patch.dict(sys.modules,modules),patch.object(group.time,'time',return_value=4800):
            group.process(Obj(connect=lambda:nullcontext(db)),['fresh'],bars,{},4800000)
    try:
        process()
        raise AssertionError('queue constraint ignored')
    except psycopg.errors.CheckViolation:
        pass
    assert db.execute('SELECT count(*) FROM signal_volume').fetchone()==(0,)
    assert db.execute("SELECT status FROM alert_followup_tracks WHERE id='fresh'").fetchone()==('active',)
    db.execute('ALTER TABLE notification_queue DROP CONSTRAINT refused')
    process()
    process()
    assert db.execute("""SELECT feed,timeframe FROM signal_volume v JOIN notification_queue q ON q.id=v.signal_id
      JOIN signal_alias_keys k ON k.reference='notification:'||q.id""").fetchall()==[('exact','5m')]
    db.rollback()
    print('Receipt and score checks passed')
