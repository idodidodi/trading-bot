"""Socket-only PostgreSQL, real routing/sender/listener, in-memory Telegram."""
import io
import json
import os
from pathlib import Path
import subprocess
import shutil
import tempfile
import threading
import unittest
from unittest.mock import patch

import psycopg
import brain_cards
import brain_daily
from datetime import datetime,timedelta
import platform_app
import telegram_checklist as listener
import telegram_delivery
import telegram_routing
import pinbar_chart
from signal_contract import signal_event


class Cards(unittest.TestCase):
    def test_review(self):
        now=datetime.now(brain_daily.ZONE)
        rows=[(str(i),'card',score,'v2',choice,now) for i,(score,choice) in enumerate(
            [(4,1),(6,-1),(4,-1),(6,1),(5,-1),(None,1)])]
        report=brain_daily.summarize(rows)
        self.assertEqual([item['review'] for item in report['candidates']],
                         ['consider promotion','consider demotion'])
        self.assertEqual((report['agreement'],report['neutral'],report['unscored']),(2,1,1))
        self.assertEqual(brain_daily.summarize([])['status'],'no votes')

    def test_delivery(self):
        if not shutil.which('initdb') and shutil.which('pg_config'):
            bindir = subprocess.check_output(['pg_config','--bindir'],text=True).strip()
            self.enterContext(patch.dict(os.environ, PATH=bindir+os.pathsep+os.environ['PATH']))
        with tempfile.TemporaryDirectory(dir='/tmp') as root:
            data=root+'/pg'
            subprocess.run(['initdb','-D',data,'-A','trust','--no-locale','-E','UTF8'],
                           check=True,stdout=subprocess.DEVNULL)
            subprocess.run(['pg_ctl','-D',data,'-l',root+'/log','-o',
                            f"-k {root} -c listen_addresses=''",'-w','start'],check=True)
            try:
                dsn=f'host={root} dbname=postgres'
                with psycopg.connect(dsn,autocommit=True) as db:
                    self.exercise(db,dsn)
            finally:
                subprocess.run(['pg_ctl','-D',data,'-m','fast','-w','stop'],check=True)

    def exercise(self,db,dsn):
        db.execute("""CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE trading_worker LOGIN;
            CREATE SCHEMA bot_runtime; CREATE SCHEMA brain_numeric;
            CREATE TABLE brain_numeric.decisions(signal_id text PRIMARY KEY,score int,policy jsonb DEFAULT jsonb_build_object('version','test-v2'));
            SET search_path TO bot_runtime,public;
            CREATE TABLE pin_bar_signals(id text PRIMARY KEY,payload text);
            CREATE TABLE telegram_checklist(id text PRIMARY KEY,bot text,original text,chat text,message_id bigint,done bool);
            CREATE TABLE telegram_checklist_offsets(bot text PRIMARY KEY,next_update bigint);
            CREATE TABLE telegram_personal_messages(id text PRIMARY KEY,bot text,state text);
            CREATE TABLE managed_config(id int,payload text)""")
        for line in Path('cloud/postgres-runtime.sql').read_text().splitlines():
            if line.startswith('CREATE TABLE IF NOT EXISTS ') and line.split('(')[0].split()[-1] in (
                    'activity_log','telegram_delivery','telegram_sound_slots'):
                db.execute(line)
        db.execute("""GRANT USAGE ON SCHEMA bot_runtime TO trading_worker;
            GRANT SELECT,INSERT,UPDATE ON ALL TABLES IN SCHEMA bot_runtime TO trading_worker;
            GRANT USAGE ON ALL SEQUENCES IN SCHEMA bot_runtime TO trading_worker""")
        db.execute(Path('cloud/brain-cards.sql').read_text())
        class Store:
            def connect(self):
                return psycopg.connect(dsn+' user=trading_worker',options='-c search_path=bot_runtime,pg_catalog')
        store=Store()
        token='123:fixture'
        bot=listener.bot_key(token)
        db.execute('INSERT INTO brain_cards.profiles(bot,actor,enabled) VALUES(%s,11,true),(%s,22,true)',(bot,bot))
        sent=[]
        def query(data,actor=11,chat=-7,message=101,uid='early'):
            return dict(id=uid,data=data,message=dict(chat=dict(id=chat),message_id=message),**{'from':dict(id=actor)})
        def request(req,**kw):
            if req.full_url.endswith('/sendPhoto'):
                parts=req.data.split(b'Content-Disposition: form-data; name="')
                fields={p.split(b'"')[0].decode():p.split(b'\r\n\r\n')[1].split(b'\r\n--')[0].decode()
                        for p in parts[1:] if not p.startswith(b'photo')}
                payload=dict(text=fields['caption'],reply_markup=json.loads(fields['reply_markup']))
            else:
                self.assertTrue(req.full_url.endswith('/sendMessage'))
                payload=json.loads(req.data)
            sent.append(payload)
            if len(sent)==1:
                with store.connect() as conn:
                    self.assertEqual(brain_cards.record(conn,token,query(button(0))), 'Pending delivery confirmation')
                self.assertEqual(votes(),[])
            return io.BytesIO(json.dumps(dict(ok=True,result=dict(chat=dict(id=-7 if len(sent)!=2 else -8),
                        message_id=100+len(sent)))).encode())
        def button(index,side=0):
            return sent[index]['reply_markup']['inline_keyboard'][-1][side]['callback_data']
        def votes():
            return db.execute('SELECT actor,choice,shown,rule_version FROM brain_cards.current_votes ORDER BY actor').fetchall()
        def click(q):
            with store.connect() as conn:
                return brain_cards.record(conn,token,q)
        pin=dict(strategy='pin-bars',source='kraken:Kraken:NEARUSD',symbol='NEARUSD',version='v1',
                 direction='bullish',candle_at=100,timeframe='1h',confirmed_at=200,open=2,high=3,low=1,close=2.24)
        sid=signal_event('pin-bars',pin)['signal_id']
        db.execute('INSERT INTO pin_bar_signals VALUES(%s,%s)',('key',json.dumps(pin)))
        db.execute('INSERT INTO brain_numeric.decisions(signal_id,score) VALUES(%s,4)',(sid,))
        with patch.dict(os.environ,dict(BRAIN_SIGNAL_CARDS='1',BRAIN_CARD_FEEDBACK='1',
                        TELEGRAM_CHECKLIST_ENABLED='true',TELEGRAM_GROUP_DISMISSAL_ENABLED='false')), \
             patch('platform_app.Store',return_value=store),patch('postgres_store.assert_worker'), \
             patch('telegram_routing.select',return_value=('-7',None)),patch('telegram_delivery.source',return_value={}), \
             patch('urllib.request.urlopen',side_effect=request),patch('pinbar_chart.render',return_value=b'PNG'):
            original='x'*1024
            self.assertEqual(brain_cards.prepare(store,token,-7,None,sid,('x','y'),original,1024),
                             (original,None,None,None))
            self.assertEqual(db.execute('SELECT count(*) FROM brain_cards.cards').fetchone(),(0,))
            event='notification:pin-bars:key'
            send=pinbar_chart.notification_sender(store,'pin-bars:key',platform_app.send_telegram)
            for _ in range(2):
                telegram_routing.deliver_routed(store,token,'-7','NEARUSD',event,send,notification_key='pin-bars:key')
            self.assertEqual(len(sent),1)
            self.assertIn('4/10',sent[0]['text'])
            self.assertEqual(votes(),[(11,1,4,'test-v2')])
            self.assertEqual(click(query(button(0),actor=33,uid='unknown')),'Unavailable')
            self.assertEqual(click(query(button(0),chat=-9,uid='chat')),'Unavailable')
            self.assertEqual(click(query(button(0),message=102,uid='wrong')),'Unavailable')
            from functools import partial
            personal=partial(brain_cards.sender(store,platform_app.send_telegram,event,None,'pin-bars:key'),
                             dismissal_user_id=11)
            telegram_delivery.deliver(store,token,'-8','Personal',event,personal)
            self.assertIn('4/10',sent[1]['text'])
            self.assertEqual(click(query(button(1),22,-8,102,'other')),'Unavailable')
            bad=query(button(1,1),11,-8,102,'bad')
            self.assertTrue(click(bad).startswith('Saved'))
            click(query(button(0),22,uid='shared'))
            click(query(button(1,1),11,-8,102,'repeat-same'))
            self.assertEqual(db.execute('SELECT count(*) FROM brain_cards.vote_changes').fetchone(),(3,))
            self.assertEqual(votes(),[(11,-1,4,'test-v2'),(22,1,4,'test-v2')])
            click(query(button(0),uid='changed'))
            self.assertEqual(click(bad),'Already received')
            self.assertEqual(votes()[0],(11,1,4,'test-v2'))
            edits=[]
            import telegram_personal
            personal_done=sent[1]['reply_markup']['inline_keyboard'][0][0]['callback_data']
            with patch('telegram_checklist.api',side_effect=lambda t,m,b: edits.append((m,b))):
                telegram_personal.process(store,token,query(personal_done,11,-8,102,'done'))
                telegram_personal.process(store,token,query(personal_done.replace(':done:',':undo:'),11,-8,102,'undo'))
            self.assertEqual(edits[2][1]['reply_markup'],sent[1]['reply_markup'])
            edits.clear()
            with patch('telegram_checklist.api',side_effect=lambda t,m,b: edits.append((m,b))):
                done=sent[0]['reply_markup']['inline_keyboard'][0][0]['callback_data']
                listener.handle(store,token,query(done))
                listener.handle(store,token,query(done.replace(':done:',':undo:')))
            self.assertEqual(edits[2][0],'editMessageCaption')
            self.assertEqual(edits[2][1]['reply_markup'],sent[0]['reply_markup'])
            self.assertIn('4/10',edits[2][1]['caption'])
            rsi=pin|dict(strategy='rsi',pivot2=100,signal_status='provisional',divergence_type='hidden')
            rsi.pop('candle_at')
            telegram_routing.deliver_routed(store,token,'-7','RSI',platform_app.signal_alert_event(rsi),
                                           platform_app.send_telegram,payload=rsi)
            self.assertIn('Unscored',sent[2]['text'])
            self.assertNotIn('5/10',sent[2]['text'])
            db.execute('INSERT INTO brain_numeric.decisions(signal_id,score) VALUES(%s,6)',(signal_event('rsi',rsi)['signal_id'],))
            self.assertEqual([json.loads(r[0])['brain_score'] for r in db.execute(
                "SELECT details FROM activity_log WHERE event='telegram-delivered' ORDER BY id")],[4,4,None])
            stop=threading.Event()
            def poll(t,method,body):
                if method=='getUpdates':
                    stop.set()
                    return [dict(update_id=44,callback_query=query(button(0,1),uid='listener'))]
                self.assertEqual(method,'answerCallbackQuery')
            with patch.dict(os.environ,dict(TELEGRAM_CHECKLIST_ENABLED='false')), \
                 patch('telegram_checklist.api',side_effect=poll),patch('local_settings.delivery_dry_run',return_value=False):
                listener._worker(store,token,False,stop)
            self.assertEqual(votes()[0],(11,-1,4,'test-v2'))
            self.assertEqual(db.execute('SELECT next_update FROM telegram_checklist_offsets').fetchone(),(45,))
            self.assertEqual(db.execute('SELECT count(*) FROM brain_cards.vote_changes').fetchone(),(5,))
            with store.connect() as conn:
                self.assertEqual(brain_cards.record(conn,'wrong:bot',query(button(0),uid='badbot')),'Unavailable')
            db.execute('CREATE ROLE brain_daily_reviewer')
            db.execute(Path('cloud/brain-daily-grants.sql').read_text())
            db.execute('INSERT INTO brain_cards.profiles(bot,actor,enabled) VALUES(%s,33,true)',(bot,))
            now=datetime.now(brain_daily.ZONE)+timedelta(days=1)
            with db.transaction():
                db.execute('SET LOCAL ROLE brain_daily_reviewer')
                brain_daily.run(db,now)
                brain_daily.run(db,now)
            reports=dict(db.execute('SELECT actor,report FROM brain_cards.daily'))
            self.assertEqual(reports[11]['agreement'],1)
            self.assertFalse(reports[11]['candidates'])
            self.assertEqual(reports[22]['candidates'][0]['shown'],4)
            self.assertEqual(reports[33]['status'],'no votes')
            self.assertEqual(reports[33]['bad'],0)
            self.assertEqual(len(reports),3)
            self.assertEqual(db.execute('SELECT score FROM brain_numeric.decisions WHERE signal_id=%s',(sid,)).fetchone(),(4,))
            with store.connect() as conn,self.assertRaises(psycopg.errors.InsufficientPrivilege):
                conn.execute('UPDATE brain_numeric.decisions SET score=1')
            if os.getenv('COMPANION_LOG_SOURCE'):
                self.check_log(db,dsn,sid)

    def check_log(self,db,dsn,sid):
        db.execute('''ALTER TABLE managed_config ADD COLUMN revision int, ADD COLUMN applied_revision int;
            CREATE TABLE main_demo_routes(symbol text,since_ms bigint,pb_since_ms bigint,enabled bool);
            CREATE TABLE main_demo_state(symbol text,since_ms bigint,cursor_ms bigint);
            CREATE TABLE signal_events(signal_id text,payload jsonb,published_at bigint,cursor bigint);
            CREATE TABLE alert_followup_routes(kind text,chat text,enabled bool);
            CREATE TABLE main_demo_events(symbol text,close_ms bigint,direction text,kind text,parents jsonb);
            CREATE TABLE main_demo_pb_events(symbol text,close_ms bigint,direction text,strategy text,parents jsonb);
            CREATE TABLE alert_followup_tracks(payload jsonb,cursor_at bigint,direction text,kind text,
                status text,event text,chat text,reason text);
            CREATE TABLE strk_volume_signals(id text,payload jsonb,status text,created_at timestamptz)''')
        config=dict(assets=[dict(provider='kraken',enabled=True,symbol='NEARUSD',companion_log_only=True)])
        db.execute('INSERT INTO managed_config VALUES(1,%s,1,1)',(json.dumps(config),))
        stamp=int(datetime.now().timestamp()*1000)
        for i,identity in enumerate([sid,'unscored']):
            payload=dict(origin='live',instrument=dict(source='kraken:Kraken:NEARUSD'),signal_id=identity,
                         timeframe='1h',direction='bullish',strategy='pin-bars',occurred_at=stamp-i,kind='detected')
            db.execute('INSERT INTO signal_events VALUES(%s,%s,%s,%s)',(identity,json.dumps(payload),stamp,i))
        source=Path(os.environ['COMPANION_LOG_SOURCE']).read_text()
        script=source.split('const script=`',1)[1].split('`;',1)[0]
        self.assertIn("psycopg.connect('dbname=trading_runtime'",script)
        script=script.replace("'dbname=trading_runtime'",repr(dsn))
        result=json.loads(subprocess.check_output([__import__('sys').executable,'-c',script],text=True))
        self.assertEqual([row[-1] for row in result['regular']],[4,None])
