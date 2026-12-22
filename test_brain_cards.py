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
    def test_edit_rate_limit(self):
        import urllib.error
        err=urllib.error.HTTPError('private',429,'limited',{},
            io.BytesIO(b'{"parameters":{"retry_after":73}}'))
        with patch('telegram_checklist.urllib.request.urlopen',side_effect=err):
            with self.assertRaises(listener.TelegramHTTPError) as caught:
                listener.api('token','editMessageCaption',{})
        self.assertEqual((caught.exception.code,caught.exception.retry_after),(429,73))
        self.assertNotIn('private',str(caught.exception))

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
            CREATE TABLE bb_pin_bar_signals(LIKE pin_bar_signals);
            CREATE TABLE trend_pin_bar_signals(LIKE pin_bar_signals);
            CREATE TABLE rsi_pb_signals(LIKE pin_bar_signals);
            CREATE TABLE ma_cross_signals(LIKE pin_bar_signals);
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
        db.execute('INSERT INTO brain_cards.profiles(bot,actor,enabled,activated_at) VALUES(%s,11,true,now()),(%s,22,true,now())',(bot,bot))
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
             patch('telegram_routing.select',return_value=('-7',None)),patch('telegram_delivery.source',side_effect=dict), \
             patch('urllib.request.urlopen',side_effect=request),patch('pinbar_chart.render',return_value=b'PNG'):
            original='x'*1024
            self.assertEqual(brain_cards.decorate(original,4,1024),(original,'4/10'))
            event='notification:pin-bars:key'
            send=pinbar_chart.notification_sender(store,'pin-bars:key',platform_app.send_telegram)
            for _ in range(2):
                telegram_routing.deliver_routed(store,token,'-7','NEARUSD',event,send,notification_key='pin-bars:key')
            self.assertEqual(len(sent),1)
            self.assertIn('Score · 4/10',sent[0]['text'])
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
            self.assertIn('Score · 5/10 …',sent[2]['text'])

            db.execute('INSERT INTO brain_numeric.decisions(signal_id,score) VALUES(%s,6)',(signal_event('rsi',rsi)['signal_id'],))
            self.assertEqual([json.loads(r[0])['brain_score'] for r in db.execute(
                "SELECT details FROM activity_log WHERE event='telegram-delivered' ORDER BY id")],[4,4,5])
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
            db.execute("UPDATE brain_cards.profiles SET activated_at=(SELECT min(created) FROM brain_cards.cards) WHERE actor=33")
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

            self.check_recovery(db,store,token,bot,query)

            self.check_late(db,store,token,query,sent,button,pin,click)

            self.check_scheduler(db,store,token,pin,sent,query,click,button)
            for strategy,table in [('bb-pin-bars','bb_pin_bar'),('trend-pin-bars','trend_pin_bar'),
                                   ('rsi-pb','rsi_pb'),('ma-cross','ma_cross')]:
                saved=dict(pin,strategy=strategy)
                db.execute(f'INSERT INTO {table}_signals VALUES(%s,%s)',('local',json.dumps(saved)))
                identity=signal_event(strategy,saved)['signal_id']
                db.execute('INSERT INTO brain_numeric.decisions(signal_id,score) VALUES(%s,5)',(identity,))
                key=strategy+':local'
                event='notification:'+key
                send=brain_cards.sender(store,platform_app.send_telegram,event,None,key)
                telegram_delivery.deliver(store,token,'-7',strategy,event,send)
                self.assertIn('5/10',sent[-1]['text'])
                self.assertNotIn('5/10 …',sent[-1]['text'])
                self.assertIn('br:',str(sent[-1]))

    def check_scheduler(self,db,store,token,pin,sent,query,click,button):
        import brain_refresh
        from unittest.mock import Mock
        edits=[]
        def editor(t,m,b):
            self.assertEqual(m,'editMessageText')
            edits.append(b)
        def due():
            db.execute("UPDATE brain_cards.refresh_jobs SET due=now() WHERE finished IS NULL")
        def run(api=editor):
            due()
            return brain_refresh.tick(store,token,api)
        def send(i,plain=False):
            s=pin|dict(candle_at=5000+i)
            key=f'queue{i}'
            db.execute('INSERT INTO pin_bar_signals VALUES(%s,%s)',(key,json.dumps(s)))
            with patch.dict(os.environ,dict(TELEGRAM_CHECKLIST_ENABLED='false' if plain else 'true')):
                telegram_routing.deliver_routed(store,token,'-7','Scheduled','notification:pin-bars:'+key,
                    platform_app.send_telegram,notification_key='pin-bars:'+key)
            self.assertIn('5/10 …',sent[-1]['text'])
            return signal_event('pin-bars',s)['signal_id']
        with patch.dict(os.environ,dict(BRAIN_LATE_SCORES='1')):
            sid=send(1)
            original=button(-1)
            mid=100+len(sent)
            self.assertTrue(click(query(original,message=mid,uid='initial-five')).startswith('Saved'))
            def report():
                return brain_daily.summarize(db.execute('''SELECT signal_id,card,shown,rule_version,choice,clicked
                    FROM brain_cards.current_votes WHERE actor=11 AND signal_id=%s''',(sid,)))
            self.assertEqual((report()['pending'],report()['neutral']),(1,0))
            self.assertIsNone(brain_refresh.tick(store,token,editor))
            self.assertEqual(run(),('waiting',0))
            self.assertIsNone(brain_refresh.tick(store,token,editor))
            db.execute("INSERT INTO brain_numeric.decisions(signal_id,score) VALUES(%s,5)",(sid,))
            def rate_limit(*args):
                raise listener.TelegramHTTPError(429,55)
            self.assertEqual(run(rate_limit),('retry',55))
            self.assertTrue(db.execute("SELECT due>now()+interval '50 seconds' FROM brain_cards.refresh_jobs").fetchone()[0])
            def lost(*args):
                editor(*args)
                raise RuntimeError('timeout')
            self.assertEqual(run(lost),('retry',0))
            self.assertEqual(run(),('updated',0))
            self.assertEqual(edits[0],edits[1])
            self.assertTrue(edits[1]['text'].endswith('5/10'))
            final=edits[1]['reply_markup']['inline_keyboard'][-1][0]['callback_data']
            self.assertTrue(click(query(final,message=mid,uid='confirmed-five')).startswith('Saved'))
            self.assertTrue(click(query(original,message=mid,uid='delayed-five')).startswith('Saved'))
            self.assertEqual((report()['pending'],report()['neutral'],report()['good']), (0,1,1))
            self.assertIsNone(run())
            sid=send(2,True)
            # Simulate a provisional message queued before the label change.
            changed=db.execute("""UPDATE brain_cards.refresh_jobs
                SET snapshot=replace(snapshot::text,'Score · ','Brain · ')::jsonb
                WHERE finished IS NULL AND control='plain' RETURNING snapshot""").fetchall()
            self.assertEqual(len(changed),1)
            self.assertIn('Brain · 5/10 …',changed[0][0]['text'])
            db.execute("INSERT INTO brain_numeric.decisions(signal_id,score) VALUES(%s,6)",(sid,))
            due()
            stop=Mock()
            stop.is_set.side_effect=[False,True]
            with patch('local_settings.delivery_dry_run',return_value=True),patch('telegram_checklist.api',side_effect=editor):
                brain_refresh.worker(store,token,True,stop)
            self.assertEqual(len(edits),2)
            stop.is_set.side_effect=[False,True]
            with patch('local_settings.delivery_dry_run',return_value=False),patch('telegram_checklist.api',side_effect=editor):
                brain_refresh.worker(store,token,False,stop)
            self.assertTrue(edits[-1]['text'].endswith('Score · 6/10'))
            self.assertNotIn('Brain',edits[-1]['text'])
            self.assertEqual(len(edits[-1]['reply_markup']['inline_keyboard']),1)
            send(3)
            db.execute("UPDATE brain_cards.refresh_jobs SET expires=now() WHERE finished IS NULL")
            self.assertEqual(run(),('expired',0))
            sid=send(4)
            db.execute("INSERT INTO brain_numeric.decisions(signal_id,score) VALUES(%s,4)",(sid,))
            def deleted(*args):
                raise listener.TelegramHTTPError(400)
            self.assertEqual(run(deleted),('rejected',0))
            self.assertIsNone(run())
            self.assertEqual(db.execute("SELECT count(*) FROM brain_cards.refresh_jobs WHERE finished IS NULL OR snapshot IS NOT NULL").fetchone(),(0,))
            self.assertEqual(len(edits),3)
            db.execute("ALTER TABLE brain_cards.refresh_jobs RENAME TO unavailable_queue")
            try:
                send(5)
            finally:
                db.execute("ALTER TABLE brain_cards.unavailable_queue RENAME TO refresh_jobs")
            self.assertIn('queue unavailable',db.execute("SELECT details FROM activity_log ORDER BY id DESC LIMIT 1").fetchone()[0])

    def check_late(self,db,store,token,query,sent,button,pin,click):
        from functools import partial
        import brain_refresh
        import telegram_personal
        from telegram_formatting import utf16_length
        edits=[]
        def edit(t,m,b):
            edits.append((m,b))
        for i,(size,personal) in enumerate([(1008,None),(1011,11),(1024,0),(12,None),(1011,None)]):
            index=len(sent)
            message=index+101
            photo=size>12
            prefix = '🌟' if i==2 else ('x\n'*18 if i==4 else '')
            text=prefix+'x'*(size-utf16_length(prefix))
            signal=pin | dict(candle_at=1000+i)
            key=f'late{i}'
            db.execute('INSERT INTO pin_bar_signals VALUES(%s,%s)',(key,json.dumps(signal)))
            sid=signal_event('pin-bars',signal)['signal_id']
            event='notification:pin-bars:'+key
            send=platform_app.send_telegram
            if photo:
                send=pinbar_chart.notification_sender(store,'pin-bars:'+key,send)
            if personal is None:
                telegram_routing.deliver_routed(store,token,'-7',text,event,send,notification_key='pin-bars:'+key)
            else:
                send=brain_cards.sender(store,send,event,None,'pin-bars:'+key)
                telegram_delivery.deliver(store,token,'-7',text,event,partial(send,dismissal_user_id=personal))
            self.assertEqual(len(sent),index+1)
            payload=sent[index]
            self.assertTrue(payload['text'].startswith(text))
            self.assertLessEqual(utf16_length(payload['text']),1024 if photo else 4096)
            self.assertIn('5/10 …',str(payload))
            done=payload['reply_markup']['inline_keyboard'][0][0]['callback_data']
            undo=done.replace(':done:',':undo:')
            original=button(index)
            card=original.split(':')[-1]
            def refresh(api=edit):
                return brain_refresh.refresh(store,token,card,done,api)
            self.assertEqual(refresh(),'waiting')
            def action(data):
                q=query(data,message=message,uid=key+data)
                if personal is None:
                    listener.handle(store,token,q)
                else:
                    telegram_personal.process(store,token,q)
            def decide():
                db.execute('INSERT INTO brain_numeric.decisions(signal_id,score) VALUES(%s,4)',(sid,))
            def transition(t,m,b):
                edit(t,m,b)
                if m.startswith('edit'):
                    if i != 4:
                        during_done = ':undo:' in b['reply_markup']['inline_keyboard'][0][0]['callback_data']
                        if during_done == (i != 1):
                            decide()
                        self.assertIn(refresh(),('inactive','waiting'))
            before=query(original,message=message,uid='before'+key)
            self.assertTrue(click(before).startswith('Saved'))
            with patch('telegram_checklist.api',side_effect=transition):
                action(done)
                self.assertEqual(refresh(),'waiting' if i in (1,4) else 'inactive')
                action(undo)
            if i==4:
                self.assertEqual(refresh(),'waiting')
                decide()
            self.assertEqual(edits[-2][1]['reply_markup'],payload['reply_markup'])
            field='caption' if photo else 'text'
            self.assertEqual(edits[-2][1][field],payload['text'])
            def lost(t,m,b):
                edit(t,m,b)
                raise RuntimeError('lost response')
            with self.assertRaisesRegex(RuntimeError,'lost response'):
                refresh(lost)
            revised=edits[-1][1]['reply_markup']['inline_keyboard'][-1][0]['callback_data']
            after=query(revised,message=message,uid='after'+key)
            self.assertEqual(click(query(revised,message=message+1,uid='wrong'+key)),'Unavailable')
            if personal==11:
                self.assertEqual(click(query(revised,actor=22,message=message,uid='other'+key)),'Unavailable')
            self.assertTrue(click(after).startswith('Saved'))
            self.assertEqual(refresh(),'updated')
            self.assertEqual(edits[-2],edits[-1])
            self.assertEqual(refresh(),'stale')
            self.assertEqual(click(after),'Already received')
            self.assertEqual(click(before),'Already received')
            self.assertTrue(click(query(original,message=message,uid='old'+key)).startswith('Saved'))
            self.assertEqual(db.execute("""SELECT shown,rule_version FROM brain_cards.vote_changes
                WHERE card=%s ORDER BY seq""",(card,)).fetchall(),[(5,'pending-5-v1'),(4,'test-v2')])
            self.assertEqual(db.execute('SELECT shown,rule_version FROM brain_cards.cards WHERE id=%s',
                                        (card,)).fetchone(),(5,'pending-5-v1'))
            method,updated=edits[-1]
            self.assertEqual(method,'editMessageCaption' if photo else 'editMessageText')
            self.assertTrue(updated[field].startswith(text))
            self.assertLessEqual(utf16_length(updated[field]),1024 if photo else 4096)
            self.assertIn('4/10',str(updated))
            self.assertNotIn('Unscored',str(updated))
            self.assertNotEqual(original,revised)
            with patch('telegram_checklist.api',side_effect=edit):
                action(done)
                action(undo)
                self.assertEqual(edits[-2][1][field],updated[field])
                self.assertEqual(edits[-2][1]['reply_markup'],updated['reply_markup'])
                if personal is not None:
                    action(done)
                    db.execute("""UPDATE telegram_personal_messages
                        SET state=jsonb_set(state::jsonb,'{delete_at}','1')::text WHERE id=%s""",
                        (done.split(':')[-1],))
                    telegram_personal.process(store,token)
                    self.assertEqual(edits[-1][0],'deleteMessage')
                    self.assertEqual(refresh(),'dismissed')
            self.assertEqual(len(sent),index+1)
        for key,status in [('bb-pin-bars:x','unknown'),('pin-bars:missing','unknown')]:
            event='notification:'+key
            send=brain_cards.sender(store,platform_app.send_telegram,event,None,key)
            telegram_delivery.deliver(store,token,'-7','unchanged',event,send)
            self.assertEqual(sent[-1]['text'],'unchanged')
            self.assertNotIn('br:',str(sent[-1]))
            details=json.loads(db.execute('SELECT details FROM activity_log ORDER BY id DESC LIMIT 1').fetchone()[0])
            self.assertEqual(details['brain_status'],status)
            self.assertNotIn('brain_score',details)

    def check_recovery(self,db,store,token,bot,query):
        # Jerusalem's fall clock change makes the second day 25 hours long.
        start=datetime(2026,10,24,12,tzinfo=brain_daily.ZONE)
        db.execute("INSERT INTO brain_cards.profiles(bot,actor,enabled) VALUES(%s,44,true)",(bot,))
        def card(i,score,version,stamp):
            key=f'{i:032x}'
            db.execute("""INSERT INTO telegram_delivery(id,owner,locked_until,accepted,message_id)
                VALUES(%s,'attempt',0,1,%s)""",(key,i))
            db.execute("""INSERT INTO brain_cards.cards
                (id,bot,chat,personal,signal_id,delivery,attempt,shown,rule_version,created)
                VALUES(%s,%s,'-9',44,'logical',%s,'attempt',%s,%s,%s)""",
                (key,bot,key,score,version,stamp))
            return key
        def vote(i,uid,stamp,side='g',expected='Saved'):
            answers=[]
            brain_cards.callback(store,token,query(f'br:{side}:{i:032x}',44,-9,i,uid),
                                 lambda t,m,b: answers.append(b['text']))
            self.assertTrue(answers[0].startswith(expected),answers)
            if expected=='Saved':
                db.execute('UPDATE brain_cards.clicks SET clicked=%s WHERE callback=%s',(stamp,uid))
        late=start+timedelta(hours=11,minutes=59)
        midnight=late+timedelta(minutes=1)
        card(201,None,None,start)
        rated=card(202,4,'v1',start)
        vote(201,'first',late)
        vote(202,'rated',late)
        vote(202,'rated',late,expected='Already received')
        with self.subTest('updated evidence'):
            self.assertEqual(db.execute("""SELECT card,shown,rule_version FROM brain_cards.current_votes
                WHERE actor=44""").fetchall(),[(rated,4,'v1')])
        card(203,4,'v1',midnight)
        vote(203,'copy',midnight)
        vote(201,'older',midnight)
        self.assertEqual(db.execute('SELECT card FROM brain_cards.current_votes WHERE actor=44').fetchall(),[(rated,)])
        revised=card(204,4,'v2',midnight+timedelta(days=2))
        vote(204,'revision',midnight+timedelta(days=2))
        vote(204,'flip',midnight+timedelta(days=3),'b')
        with self.subTest('missed days'):
            db.execute(Path('cloud/brain-cards.sql').read_text())
            with self.assertRaisesRegex(RuntimeError,'activation'):
                brain_daily.run(db,midnight)
            self.assertEqual(db.execute("SELECT count(*) FROM brain_cards.daily WHERE actor=44").fetchone(),(0,))
            db.execute("UPDATE brain_cards.profiles SET activated_at=%s WHERE actor=44",(start,))
            db.execute("""INSERT INTO brain_cards.daily VALUES(%s,44,%s,'{"status":"original"}')""",
                       (bot,start.date()-timedelta(days=1)))
            with db.transaction():
                db.execute('SET LOCAL ROLE brain_daily_reviewer')
                for _ in range(2):
                    brain_daily.run(db,midnight+timedelta(days=4,hours=7))
            rows=db.execute('SELECT day,report FROM brain_cards.daily WHERE actor=44 ORDER BY day').fetchall()
            self.assertEqual([d for d,r in rows],[start.date()+timedelta(days=i) for i in range(-1,5)])
            original,first,copy,gap,revision,flip=[r for d,r in rows]
            self.assertEqual(original,{'status':'original'})
            self.assertEqual(first['from'],start.isoformat())
            self.assertEqual(copy['from'],midnight.isoformat())
            self.assertEqual(copy['until'],(midnight+timedelta(days=1)).isoformat())
            self.assertEqual((first['good'],first['unscored'],first['candidates'][0]['card']),(1,0,rated))
            self.assertEqual((copy['status'],copy['good']),('no votes',0))
            self.assertEqual(gap['status'],'unavailable')
            self.assertNotIn('bad',gap)
            self.assertEqual((revision['candidates'][0]['card'],revision['candidates'][0]['rule_version']),(revised,'v2'))
            db.execute("UPDATE brain_cards.daily SET report='{}' WHERE actor=44 AND day=%s",(start.date(),))
            with db.transaction():
                db.execute('SET LOCAL ROLE brain_daily_reviewer')
                brain_daily.run(db,midnight+timedelta(days=4,hours=7))
            self.assertEqual(db.execute('SELECT report FROM brain_cards.daily WHERE actor=44 AND day=%s',
                                        (start.date(),)).fetchone(),({},))
            self.assertEqual((flip['bad'],flip['agreement'],flip['candidates']),(1,1,[]))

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
