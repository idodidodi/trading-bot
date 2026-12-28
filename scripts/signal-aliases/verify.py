"""Disposable Unix-socket database, fake Telegram transport and no worker."""
import concurrent.futures, functools, io, json, os, subprocess, tempfile
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import patch

import psycopg
import signal_aliases as ids
import signal_service, signal_contract, telegram_delivery, telegram_checklist
import telegram_dismissal, brain_refresh, platform_app, pin_bars

HERE = Path(__file__).resolve().parent
SCHEMA = """
CREATE ROLE trading_worker;
CREATE SCHEMA bot_runtime;
GRANT USAGE ON SCHEMA bot_runtime TO trading_worker;
CREATE SCHEMA brain_cards;
CREATE TABLE signal_stream_clock(id int,value bigint);
INSERT INTO signal_stream_clock VALUES (1,0);
CREATE TABLE signal_events(cursor bigint,event_id text unique,signal_id text,published_at bigint,payload jsonb);
CREATE TABLE telegram_delivery(id text primary key,owner text,locked_until float,accepted int default 0,
                               attempts int default 0,message_id bigint,outcome text);
CREATE TABLE activity_log(occurred float,event text,details text);
CREATE TABLE telegram_checklist(id text primary key,bot text,original text,chat text,message_id bigint,done boolean default false);
CREATE TABLE telegram_personal_messages(id text primary key,bot text,state text);
CREATE TABLE brain_cards.cards(id text primary key,bot text,chat text,personal bigint,signal_id text,
                              delivery text,attempt text,shown int,rule_version text);
CREATE TABLE brain_cards.refresh_jobs(card text primary key,control text,snapshot jsonb);
CREATE TABLE brain_cards.revisions(id text,card text unique,shown int,rule_version text);
CREATE TABLE brain_cards.fake_result(data jsonb);
CREATE FUNCTION brain_cards.machine(text) RETURNS jsonb LANGUAGE sql AS
  $$ SELECT data FROM brain_cards.fake_result $$;
"""

class Store:
    def connect(self):
        return psycopg.connect(host=str(self.folder),dbname='postgres',port=55432,
                               options='-c search_path=bot_runtime,pg_catalog')

store = Store()
def cluster(*args):
    subprocess.run(['pg_ctl','-D',store.folder/'db','-l',store.folder/'server.log','-w',*args],check=True)

def start():
    cluster('start','-o',f"-k {store.folder} -p 55432 -c listen_addresses=''")

def allocate(i):
    with store.connect() as db:
        db.execute('SET LOCAL ROLE trading_worker')
        ids.bind(db,'shared','crypto','4h',['route'])
        ids.bind(db,'sample'+str(i),'equity','1h')
        return ids.lookup(db,'route')['signal_alias']

def check_history():
    import sys, types
    from unittest.mock import MagicMock
    with store.connect() as db:
        db.execute("""
          CREATE TABLE main_demo_routes(symbol text,since_ms bigint,pb_since_ms bigint,enabled boolean);
          CREATE TABLE main_demo_state(symbol text,since_ms bigint,cursor_ms bigint);
          CREATE TABLE managed_config(payload jsonb,revision int,applied_revision int);
          CREATE TABLE main_demo_events(symbol text,close_ms bigint,direction text,kind text,parents jsonb);
          CREATE TABLE main_demo_pb_events(symbol text,close_ms bigint,direction text,strategy text,parents jsonb);
          CREATE TABLE strk_volume_signals(id text,payload jsonb,status text,created_at timestamptz);
          INSERT INTO strk_volume_signals VALUES('vol','{"checkpoint":1}','sent',now()),('legacy','{"checkpoint":3}','sent',now()),
           ('hidden','{"checkpoint":2}','sent',now());
        """)
        ids.bind(db,'vol','crypto','1h')
        ids.bind(db,'hidden','crypto','1h')
    # No live history, approval receipts or ledger writes.
    delivery=MagicMock()
    ledger=delivery.connect.return_value.__enter__.return_value
    ledger.execute.return_value.fetchone.return_value=(0,)
    ledger.execute.return_value.__iter__.return_value=[('vol',),('legacy',)]
    with patch.dict(sys.modules,{'brain':types.ModuleType('brain'),'brain.delivery':delivery}):
        import companion_history
        connect=psycopg.connect
        def local(*args,**kwargs):
            return connect(host=str(store.folder),dbname='postgres',port=55432,options=kwargs['options'])
        with patch('psycopg.connect',side_effect=local):
            result=companion_history.history()
    assert set(result['aliases'])=={'vol'} and result['aliases']['vol']['signalAlias'].startswith('C-1H-')
    assert {r[0] for r in result['volume']}=={'vol','legacy'}
    print('History reader preserves legacy and approval filtering')


def check():
    with store.connect() as db:
        db.execute(SCHEMA)
    with store.connect() as db:
        db.execute((HERE/'migration.sql').read_text())
    with concurrent.futures.ThreadPoolExecutor(10) as pool:
        assert len(set(pool.map(allocate,range(40))))==1
    with store.connect() as db:
        assert db.execute('SELECT count(distinct serial_no) FROM signal_aliases').fetchone()==(41,)
        assert ids.lookup(db,'sample0')['signal_alias'].startswith('S-1H-')
        db.execute("ALTER TABLE signal_aliases ALTER COLUMN serial_no RESTART WITH 1000000")
        ids.bind(db,'seven','forex','monthly')
        assert ids.lookup(db,'seven')['signal_alias']=='F-1MO-1000000'
        ids.bind(db,'other','index','daily')
        assert ids.lookup(db,'other')['signal_alias'].startswith('O-1D-')
        s=dict(direction='bullish',symbol='TEST',timeframe='4h',source='kraken:Kraken:TEST',
               market='crypto',confirmed_at=1798308000000,version='fixture',close=2.1,
               classic_trend=dict(as_of=1798308000000,stage='Downtrend',method='swing-2-v1'))
        event='notification:pin-bars:test'
        for _ in range(2):
            signal_service.publish(db,'pin-bars',s,alias_route=event)
        raw=signal_contract.signal_event('pin-bars',s)
        payload,=db.execute('SELECT payload FROM signal_events').fetchone()
        assert {k:v for k,v in payload.items() if k not in ('cursor','published_at')}==raw
        sid=raw['signal_id']
        alias=ids.lookup(db,sid)['signal_alias']
        assert ids.lookup(db,event)['signal_alias']==alias
        signal_service.publish(db,'pin-bars',s,alias_route='another')
        assert ids.lookup(db,'another')['signal_alias']==alias
        root=dict(s,pivot2=1234)
        parent=platform_app.signal_alert_event(root)
        ids.link(db,parent,event)
        import chasing_runtime
        db.execute('CREATE TABLE chasing_outbox(id text primary key,session_id text,event text)')
        for name in ('alice','bob'):
            chasing_runtime.enqueue(db,dict(root=root,version='v',id=name),
                dict(kind='chase',at=100,signal=dict(s,timeframe='5m')))
        chase=ids.lookup(db,'alice:chase:100')
        assert chase==ids.lookup(db,'bob:chase:100') and chase['parent_aliases']==[alias]
        assert chase['signal_alias'].startswith('C-4H-')
        higher=dict(id='a',setup_id='x',higher='weekly',kind='higher')
        cycle=dict(id='test',expires=99,events=[higher,dict(higher,id='b',kind='lower')])
        ids.stock(db,cycle,cycle['events'])
        lower=ids.lookup(db,'stock-rsi-watch:b')
        assert lower['signal_alias'].startswith('S-1W-') and lower['parent_aliases']==[ids.lookup(db,'stock-rsi-watch:a')['signal_alias']]
        signal_service.publish(db,'pin-bars',dict(s,symbol='OLD',source='old'),origin='replay',alias_route='legacy')
        assert not ids.lookup(db,'legacy')
        t=dict(id='track',source='x',direction='bullish',kind='pin-bars',
               payload=dict(parent_event=event,asset=dict(market='crypto'),timeframe='4h',parent_at=123))
        t2=dict(t,id='track2',payload=dict(t['payload'],parent_event='route',timeframe='1h',parent_at=124))
        ids.group(db,'first',[t,t2],789)
        ids.group(db,'other-copy',[t2,t],789)
        child=ids.lookup(db,'notification:first')
        assert child==ids.lookup(db,'notification:other-copy')
        assert alias in child['parent_aliases'] and child['signal_alias']!=alias
        assert child['signal_alias'].startswith('C-4H-')
        ids.direct(db,'TEST',789,'bullish',[dict(kind='rsi',payload=dict(parent_at=1,frame='1h'))])
        assert ids.lookup(db,'main-demo-followups-v1:TEST:789:bullish')['parent_aliases']
    cluster('stop')
    start()
    with store.connect() as db:
        assert ids.lookup(db,event)['signal_alias']==alias
    print('Concurrent allocation, seven digits, canonical event, lineage, replay and database restart passed')
    with patch.dict(os.environ,BRAIN_SIGNAL_CARDS='1',BRAIN_CARD_FEEDBACK='1',BRAIN_LATE_SCORES='1',
                    TELEGRAM_CHECKLIST_ENABLED='true'),patch('platform_app.Store',return_value=store), \
            patch('postgres_store.assert_worker'),patch('telegram_delivery.source',side_effect=dict), \
            patch('urllib.request.urlopen',side_effect=fake):
        for i,(photo,personal,units) in enumerate([(False,None,0),(True,12,0),(True,None,1008),
                                                  (True,12,1011),(True,None,1024),(True,12,1024)]):
            text=pin_bars.message(s)
            if units:
                text+='\n🚀'+('x'*(units-len(text)-3))
            chat=str(500+i)
            send=functools.partial(platform_app.send_telegram,rating_id=sid,
                                   photo=b'fixture' if photo else None,dismissal_user_id=personal)
            def deliver():
                return telegram_delivery.deliver(store,'fixture',chat,text,event,send,silent=True)
            assert deliver()=='sent' and deliver()=='suppressed'
            assert len(requests)==i+1
            body=requests[-1]
            field='caption' if photo else 'text'
            assert alias in json.dumps(body)
            assert len(body[field].encode('utf-16-le'))//2 <= (1024 if photo else 4096)
            assert 'Trend: Downtrend' in body[field] and 'Price: 2.1' in body[field]
            if units:assert '🚀'+text.split('🚀')[1] in body[field]
            for entity in body[field+'_entities' if photo else 'entities']:
                off=entity['offset']*2
                data=body[field].encode('utf-16-le')[off:off+2*entity['length']]
                assert len(data)==entity['length']*2 and data.decode('utf-16-le').strip()
            rows=body['reply_markup']['inline_keyboard']
            assert len(rows[-1])==2 and 'Good' in str(rows) and 'Bad' in str(rows)
            with store.connect() as db:
                logged=json.loads(db.execute("SELECT details FROM activity_log WHERE details::jsonb->>'chat_id'=%s",(chat,)).fetchone()[0])
                assert logged['signal_alias']==alias and logged['brain_signal_id']==sid
                card,control,snapshot=db.execute("""SELECT card,control,snapshot FROM brain_cards.refresh_jobs
                    JOIN brain_cards.cards ON id=card WHERE chat=%s""",(chat,)).fetchone()
                db.execute("""INSERT INTO brain_cards.fake_result VALUES ('{"score":4,"version":"test"}')""")
            edits=[]
            def edit(token,method,data):
                if method.startswith('edit'):edits.append(data)
            assert brain_refresh.refresh(store,'fixture',card,control,edit,snapshot)=='updated'
            assert '4/10' in str(edits[0]) and alias in str(edits[0])
            with store.connect() as db:
                db.execute('DELETE FROM brain_cards.fake_result')
                if personal:
                    state=db.execute('SELECT state FROM telegram_personal_messages WHERE id=%s',
                                     (control.split(':')[-1],)).fetchone()[0]
                    item=telegram_dismissal.DismissibleMessage.restore(json.loads(state))
            for action in ('done','undo'):
                query=dict(id='q',data=control.replace(':done:',':'+action+':'),
                           message={'chat':{'id':int(chat)},'message_id':100+i})
                if personal:
                    query['from']={'id':personal}
                    assert item.handle(query,functools.partial(edit,'fixture'))
                else:
                    with patch('telegram_checklist.api',side_effect=edit):
                        telegram_checklist.handle(store,'fixture',query)
                assert alias in str(edits[-1]) and edits[-1]['message_id']==100+i
            assert edits[-1][field]==edits[0][field] and edits[-1]['reply_markup']==edits[0]['reply_markup']
        import telegram_routing, telegram_personal
        with store.connect() as db:
            db.execute("CREATE TABLE telegram_event_routes(event text,market text,strategy text)")
            db.execute("INSERT INTO telegram_event_routes VALUES(%s,'crypto','pin-bars')",(event,))
            db.execute("CREATE TABLE pin_bar_signals(id text,payload text)")
            db.execute("INSERT INTO pin_bar_signals VALUES('test',%s)",(json.dumps(s),))
            db.execute("""CREATE TABLE telegram_personal_events(user_id int,event text,chat text,
                          route text,enabled boolean,PRIMARY KEY(user_id,event))""")
        person=dict(user_id=2,telegram_user_id=12,routes={'crypto.pin-bars':'991'},enabled={},created_at=0)
        with patch('telegram_routing.select',return_value=('990','')), \
             patch('velotrade_watchlist.deliver_if_owned',return_value=None), \
             patch('telegram_portfolio.deliver_portfolio'), patch('near_alerts.allows_destination',return_value=True), \
             patch('telegram_asset_subscriptions.deliver_subscriptions'), \
             patch('telegram_personal.recipients',return_value=[person]):
            def routed(sender):
                return telegram_routing.deliver_routed(store,'fixture','990',pin_bars.message(s),event,
                                sender,silent=True,notification_key='pin-bars:test')
            def fail(*args,**kwargs):
                assert kwargs['source_identity']['signal_alias']==alias
                raise TimeoutError()
            try:routed(fail)
            except TimeoutError:pass
            else:raise AssertionError('failure fixture')
            with store.connect() as db:
                db.execute('UPDATE telegram_delivery SET locked_until=0 WHERE outcome IS NULL')
            import pinbar_chart
            with patch('pinbar_chart.render',return_value=b'fixture'):
                chart=pinbar_chart.notification_sender(store,'pin-bars:test',platform_app.send_telegram)
                assert routed(chart)=='sent'
            assert routed(platform_app.send_telegram)=='suppressed'
            assert [str(b['chat_id']) for b in requests[6:]]==['990','991']
            assert all(alias in b['caption'] and 'Good' in str(b) for b in requests[6:])
        assert ids.annotate('Legacy',{},1024)==('Legacy',None)
        assert telegram_delivery.deliver(store,'fixture','992','Legacy','legacy',platform_app.send_telegram,silent=True)=='sent'
        assert requests[-1]['text']=='Legacy'
        from alert_followups import message as followup_message
        with store.connect() as db:
            ids.group(db,'alert-followup:fixture',[t2,t],789)
            db.execute('CREATE TABLE alert_followup_routes(kind text,chat text,enabled boolean,enrolled_at bigint)')
            db.execute("INSERT INTO alert_followup_routes VALUES('pin-bars','993',true,0)")
            db.execute("""CREATE TABLE alert_followup_tracks(payload jsonb,cursor_at bigint,direction text,kind text,
                       status text,event text,chat text,reason text)""")
            db.execute("""INSERT INTO alert_followup_tracks VALUES('{"parent_at":123}',789,'bullish',
                       'pin-bars','triggered','alert-followup:fixture','993',null)""")
        for track in [t,t2]:
            track['payload'].update(reference=2,low=1,high=3,asset=dict(id='TEST',market='crypto'))
        message=followup_message([t,t2],dict(direction='bullish',price2=2.1,confirmed_at=789))
        assert telegram_routing.deliver_routed(store,'fixture','990',message,'notification:alert-followup:fixture',
            platform_app.send_telegram,silent=True)=='sent'
        assert all(x in requests[-1]['text'] for x in ['5m','Parent ID:',alias,child['signal_alias']])
        with patch.dict(os.environ,TELEGRAM_CHECKLIST_ENABLED='false'):
            plain=functools.partial(platform_app.send_telegram,rating_id=sid,photo=b'fixture')
            telegram_delivery.deliver(store,'fixture','994','🚀'*512,event,plain,silent=True)
            with store.connect() as db:
                card,control,snapshot=db.execute("""SELECT card,control,snapshot FROM brain_cards.refresh_jobs
                    JOIN brain_cards.cards ON id=card WHERE chat='994'""").fetchone()
                db.execute("""INSERT INTO brain_cards.fake_result VALUES ('{"score":6,"version":"test"}')""")
            assert control=='plain' and brain_refresh.refresh(store,'fixture',card,control,edit,snapshot)=='updated'
            assert edits[-1]['caption']=='🚀'*512 and alias in str(edits[-1]) and '6/10' in str(edits[-1])
    print('Routed send, retry with expired lease, duplicate suppression, legacy presentation passed')
    check_history()
    print('Receipts, suppression, Unicode, shared and personal edits, Good/Bad, Done/Undo passed')

requests=[]
def fake(req,timeout):
    if req.full_url.endswith('/sendPhoto'):
        raw=('Content-Type: '+req.get_header('Content-type')+'\r\n\r\n').encode()
        parts=BytesParser().parsebytes(raw+req.data).get_payload()
        body={p.get_param('name',header='content-disposition'):p.get_payload(decode=True).decode() for p in parts}
        for k in ('caption_entities','reply_markup'):body[k]=json.loads(body[k])
    else:
        body=json.loads(req.data)
    mid=100+len(requests)
    requests.append(body)
    return io.StringIO(json.dumps(dict(ok=True,result=dict(chat=dict(id=int(body['chat_id'])),message_id=mid))))

if __name__=='__main__':
    with tempfile.TemporaryDirectory(dir='/private/tmp' if Path('/private/tmp').exists() else '/tmp') as tmp:
        store.folder=Path(tmp)
        subprocess.run(['initdb','-D',store.folder/'db','-A','trust','--no-locale','-E','UTF8'],check=True,stdout=subprocess.DEVNULL)
        start()
        try:check()
        finally:cluster('stop')
