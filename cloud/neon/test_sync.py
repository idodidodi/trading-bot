"""Requires two disposable Unix-socket databases. All fixture writes roll back."""
import os
from pathlib import Path
import unittest

import psycopg
from psycopg.types.json import Jsonb
from sync import seed, reconcile, snapshot, check_config, MANAGED

INST='00000000-0000-0000-0000-000000000009'
OWNER='00000000-0000-0000-0000-000000000001'
VIEWER='00000000-0000-0000-0000-000000000002'


class Sync(unittest.TestCase):
    def setUp(self):
        if os.getenv('PGDATABASE')!='trading_bot_test' or not os.getenv('PGHOST','').startswith('/'):
            self.skipTest('Unix socket disposable fixture required')
        self.local=psycopg.connect('')
        self.cloud=psycopg.connect('dbname=neon_fixture')
        for db in [self.local,self.cloud]:
            self.addCleanup(db.close)
        db=self.local
        db.execute(Path(__file__).with_name('local.sql').read_text())
        db.execute('INSERT INTO auth.users VALUES(%s),(%s)',(OWNER,VIEWER))
        db.execute('INSERT INTO public.dashboard_installations VALUES(%s,%s)',(INST,OWNER))
        db.execute("INSERT INTO public.dashboard_members VALUES(%s,%s,'viewer')",(INST,VIEWER))
        db.execute("INSERT INTO api_private.clerk_identities VALUES('issuer','user_1',%s,true),('issuer','user_2',%s,true)",(OWNER,VIEWER))
        db.execute('INSERT INTO bot_runtime.runtime_control VALUES(1,%s,true,false)',(INST,))
        db.execute("""INSERT INTO bot_runtime.managed_config VALUES(1,7,6,
          '{"assets":[{"id":"TEST","enabled":false}],"timeframes":["daily"]}')""")
        db.execute("INSERT INTO bot_runtime.telegram_asset_subscriptions(chat,asset,timeframes) VALUES('-123','NEARUSD','{daily}')")
        seed(db,self.cloud,INST)

    def call(self,path,body=None,user='user_1'):
        with self.cloud.transaction():
            self.cloud.execute('SET LOCAL ROLE config_gateway')
            answer=self.cloud.execute("SELECT api_private.config_request('issuer',%s,%s,%s,%s)",
                 (user,INST,'/api/'+path,Jsonb(body or {}))).fetchone()[0]
            self.cloud.execute('RESET ROLE')
            return answer['result']

    def sync(self):
        with self.local.transaction(), self.cloud.transaction():
            self.local.execute('SET LOCAL ROLE config_receiver')
            self.cloud.execute('SET LOCAL ROLE config_replica')
            reconcile(self.local,self.cloud,INST)
            self.local.execute('RESET ROLE')
            self.cloud.execute('RESET ROLE')

    def test_reconnect(self):
        for route in ['assets','telegram-alerts','telegram-routing','near-alerts',
                      'chasing-settings','chasing-registration','crypto-auto-chase-settings']:
            self.assertIsNotNone(self.call(route))
        self.call('assets',dict(action='bulk',revision=7,tickers='ABC'))
        self.call('assets',dict(action='bulk',revision=8,tickers='XYZ'))
        self.call('telegram-routing',dict(action='save',revision=0,routes={'general':'-123'}))
        self.call('near-alerts',dict(action='save',revision=0,subscriptions={'rsi':['4h'],'trend-pin-bars':[]}))
        self.call('telegram-alerts',dict(action='save',revision=0,enabled={},silent={'general':True}),user='user_2')
        self.sync()
        self.sync()
        self.assertEqual(snapshot(self.local,INST),snapshot(self.cloud,INST))
        self.assertEqual(self.local.execute('SELECT revision,applied_revision FROM bot_runtime.managed_config').fetchone(),(9,6))
        self.assertEqual(self.local.execute('SELECT count(*) FROM bot_runtime.config_history').fetchone()[0],1)

    def test_conflict(self):
        self.local.execute('UPDATE bot_runtime.managed_config SET revision=8')
        self.sync()
        self.assertEqual(self.call('assets')['revision'],8)
        self.local.execute('UPDATE bot_runtime.managed_config SET revision=9')
        self.call('assets',dict(action='bulk',revision=8,tickers='ABC'))
        with self.assertRaisesRegex(ValueError,'Concurrent'):
            self.sync()
        self.assertNotIn('ABC',snapshot(self.local,INST)[MANAGED])

    def test_failed_apply_rolls_back(self):
        self.call('assets',dict(action='bulk',revision=7,tickers='ABC'))
        self.cloud.execute('DELETE FROM bot_runtime.telegram_asset_subscriptions')
        with self.assertRaisesRegex(ValueError,'Parity'):
            self.sync()
        self.assertNotIn('ABC', snapshot(self.local,INST)[MANAGED])
        self.assertEqual(self.local.execute('SELECT version FROM api_private.config_checkpoint').fetchone()[0],1)

    def test_denied(self):
        for route,body,user in [('assets',{},'user_unknown'),('logs',{},'user_1'),
                               ('assets',{'action':'bulk','revision':7,'tickers':'X'},'user_2'),
                               ('telegram-routing',{},'user_2')]:
            with self.assertRaises(psycopg.Error):
                self.call(route,body,user)
        with self.assertRaises(ValueError):
            check_config({'assets':[{'api_key':'fake'}]})
        with self.assertRaises(ValueError):
            seed(self.local,self.cloud,INST)
