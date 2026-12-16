import os
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import main_demo_followups as md


def watch(kind='rsi'):
    return dict(kind=kind,direction='bullish',payload=dict(reference=100,low=97,high=102))


class Isolation(unittest.TestCase):
    def test_no_default_worker(self):
        with patch.dict(os.environ,{'MAIN_DEMO_FOLLOWUPS':'0'}),patch.object(md.threading,'Thread') as thread:
            md.start(None,None,None)
            thread.assert_not_called()

    def test_cancel_before_hit_and_later_only(self):
        bars=[SimpleNamespace(end=i,high=100,low=99,close=100) for i in (1,2)]
        active,events=md.advance(bars,[],{1:[watch(),watch('pin-bars')]},{(1,'bullish'),(2,'bullish')})
        self.assertEqual(list(events),[(2,'bullish')])
        self.assertEqual([w['kind'] for w in events[2,'bullish']],['pin-bars'])
        self.assertFalse(active)

    def test_merge_cross_kind_once(self):
        bars=[SimpleNamespace(end=i,high=100.5,low=99.1,close=100) for i in (1,2)]
        active,events=md.advance(bars,[watch(),watch('pin-bars')],{},{(1,'bullish'),(2,'bullish')})
        self.assertEqual(len(events[1,'bullish']),2)
        self.assertEqual(len(events),1)
        self.assertFalse(active)

    def test_non_target(self):
        with self.assertRaises(ValueError):
            md.history('PF_STRKUSD',0)

    @unittest.skipUnless(os.getenv('MAIN_DEMO_TEST_SOCKET'),'requires disposable DB')
    def test_db(self):
        import psycopg
        host=os.environ['MAIN_DEMO_TEST_SOCKET']
        self.assertTrue(host.startswith('/private/tmp/mdtest.'))
        with psycopg.connect(host=host,dbname='trading_bot_test',port=59463) as db:
            db.execute('CREATE SCHEMA bot_runtime')
            db.execute('CREATE ROLE trading_worker')
            db.execute('GRANT USAGE ON SCHEMA bot_runtime TO trading_worker')
            db.commit()
            sql=Path('cloud/main-demo-followups.sql').read_text()
            db.execute(sql);db.execute(sql)
            db.execute('SET search_path=bot_runtime,pg_catalog')
            self.assertEqual(db.execute('SELECT count(*) FROM main_demo_routes WHERE enabled').fetchone()[0],0)
            t=int(time.time()//300)*md.STEP
            since=t-7200000
            db.execute('UPDATE main_demo_routes SET enabled=true,since_ms=%s',(since,))
            db.execute('SET ROLE trading_worker')
            for sym in md.SYMBOLS:
                bars=[SimpleNamespace(start=t-md.HISTORY*md.STEP)]
                with patch.object(md,'evaluate',return_value=([],{(t,'bullish'):[watch()]})) as f:
                    md.persist(db,sym,since,t-md.STEP,bars,t)
                    f.assert_not_called()
                    md.persist(db,sym,since,t,bars,t)
                    md.persist(db,sym,since,t,bars,t)
                    f.assert_called_once()
            self.assertEqual(len(md.export(db)),3)
            db.execute('RESET ROLE')
            db.execute('UPDATE main_demo_routes SET enabled=false')
            self.assertFalse(md.export(db))
            db.execute('UPDATE main_demo_routes SET enabled=true,since_ms=%s',(t,))
            self.assertFalse(md.export(db))
