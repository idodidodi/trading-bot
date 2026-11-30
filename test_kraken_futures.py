import io
import json
import unittest
from datetime import datetime, timezone
from unittest.mock import patch

from kraken_feed import fetch_kraken
from kraken_futures import fetch, monthly
from scanner import Candle

ASSET = dict(id='NEARUSD',provider='kraken',exchange='Kraken',symbol='PF_NEARUSD',
             market='crypto',feed_confirmed=True,enabled=True,timeframes=['15m','monthly'])
START = 1796025600000 # 30 Nov 2026 10:00 Israel


def row(start, close='2.9794'):
    return dict(time=start,open='2.991',high='2.9961',low='2.9628',close=close,volume='7309')


class FuturesTests(unittest.TestCase):
    def request(self,data,frame='15m',now=START+900000):
        with patch('kraken_feed.pace_public_request'), patch('kraken_futures.urllib.request.urlopen',return_value=io.StringIO(json.dumps(data))) as req:
            bars=fetch(ASSET,frame,now)
        return bars,req.call_args.args[0]

    def test_exact_trade_contract_and_closed_candle_boundary(self):
        bars,url=self.request({'candles':[row(START),row(START+900000,'2.9822')]})
        self.assertIn('/trade/PF_NEARUSD/15m?',url)
        self.assertEqual([(c.start,c.end,c.close) for c in bars],[(START,START+900000,2.9794)])
        self.assertEqual(bars.next_close_at,START+1800000)
        self.assertEqual(bars.volumes,{START:7309})
        before,_=self.request({'candles':[row(START)]},now=START+899999)
        self.assertEqual(before,[])

    def test_dispatch_never_calls_spot(self):
        with patch('kraken_futures.fetch',return_value=['futures']) as futures,patch('kraken_feed.urllib.request.urlopen') as spot:
            self.assertEqual(fetch_kraken(ASSET,'monthly'),['futures'])
        futures.assert_called_once_with(ASSET,'monthly');spot.assert_not_called()

    def test_invalid_data_fails_closed(self):
        for rows in [[row(START),row(START)], [row(START)|{'close':'nan'}],
                     [row(START)|{'volume':'-1'}],[row(START)|{'time':START+1}],
                     [row(START)|{'high':'1'}]]:
            with self.subTest(rows=rows),self.assertRaises(ValueError):self.request({'candles':rows})
        with self.assertRaises(ValueError):self.request({'error':'unavailable'})

    def test_months_use_complete_calendar_days_and_skip_inception(self):
        start=int(datetime(2024,2,1,tzinfo=timezone.utc).timestamp()*1000)
        bars=[Candle(start+i*86400000,start+(i+1)*86400000,2,3,1,2.5) for i in range(29)]
        volumes={b.start:1 for b in bars}
        result,totals=monthly(bars,volumes,bars[-1].end)
        self.assertEqual(len(result),1);self.assertEqual(result[0].end,bars[-1].end)
        self.assertEqual(totals,{start:29})
        self.assertEqual(monthly(bars,volumes,bars[-1].end-1)[0],[])
        self.assertEqual(monthly(bars[1:],volumes,bars[-1].end)[0],[])
        with self.assertRaises(ValueError):monthly(bars[:5]+bars[6:],volumes,bars[-1].end)

    def test_configuration_profiles_labels_and_identity(self):
        from near_futures_cutover import configure
        from managed_assets import for_timeframe
        from rsi_profiles import for_asset
        from platform_app import load_rules
        from rsi_context import target
        from scan_schedule import identity
        from alert_display import public_text
        spot=ASSET|dict(symbol='NEAR/USD',provider='twelvedata',exchange='Binance',timeframe_providers={'15m':'kraken'},scan_strategies=['rsi'],strategy_timeframes={'rsi':['15m']})
        original={'assets':[spot]}
        config=configure(original);future=config['assets'][0]
        self.assertEqual(spot['symbol'],'NEAR/USD')
        self.assertEqual(future['strategy_timeframes'],spot['strategy_timeframes'])
        self.assertEqual(future['scan_strategies'],spot['scan_strategies'])
        self.assertEqual(future['tradingview_symbol'],'KRAKEN:NEARUSD.PM')
        self.assertEqual(for_timeframe(future,'monthly')['symbol'],'PF_NEARUSD')
        self.assertTrue(target(future))
        self.assertEqual(for_asset(load_rules(),future,'5m')['rsi_period'],14)
        self.assertEqual(for_asset(load_rules(),future,'15m')['rsi_period'],3)
        self.assertNotEqual(identity(for_timeframe(spot,'15m'),'15m',load_rules()),identity(future,'15m',load_rules()))
        text=public_text('BULLISH RSI divergence\nkraken:Kraken:PF_NEARUSD · 15m')
        self.assertIn('NEAR/USD Perpetual',text);self.assertIn('Kraken Futures',text)

    def test_monthly_snapshot_cache_accepts_calendar_frame(self):
        from shared_kraken import fetch as cached, candles
        from scanner import ProviderCandles
        candles.clear()
        rows=ProviderCandles([],[]);rows.next_close_at=START+86400000
        with patch('kraken_feed.fetch_kraken',return_value=rows) as get:
            self.assertIs(cached(ASSET,'monthly',START),rows)
            self.assertIs(cached(ASSET,'monthly',START+1000),rows)
        get.assert_called_once();candles.clear()


from test_postgres_support import PostgresTestCase, TestStore

class FuturesScannerTests(PostgresTestCase):
    def test_switch_baselines_futures_without_reusing_spot_candles_or_alerting_history(self):
        from dataclasses import replace
        from managed_assets import ensure, cache_candles, change
        from near_futures_cutover import configure
        from scanner import scan_once,prepare_store,ProviderCandles
        from platform_app import load_rules
        from test_scanner import fixture
        store=TestStore();prepare_store(store)
        now=START+900000
        bars=ProviderCandles([replace(c,start=now-(260-i)*900000,end=now-(259-i)*900000) for i,c in enumerate(fixture())],[])
        bars.next_close_at=now+900000
        spot=ASSET|dict(symbol='NEAR/USD',timeframes=['15m'],scan_strategies=['rsi'])
        original={'assets':[spot],'timeframes':['15m']}
        state=ensure(store,original)
        cache_candles(store,spot,'15m',bars)
        with store.connect() as db:
            db.execute('INSERT INTO scan_state VALUES(%s,%s,%s)',('kraken:Kraken:NEAR/USD','15m',now-900000))
        asset=configure(original)['assets'][0]
        change(store,{'action':'save','revision':state['revision'],'asset':asset})
        with patch('kraken_feed.fetch_kraken',return_value=bars),patch('scanner.time.sleep'):
            rows=scan_once(store,original,load_rules(),now)
        self.assertEqual(rows[0]['status'],'baseline set',rows)
        self.assertEqual(store.rows(),[])
        with store.connect() as db:
            feeds={r[0] for r in db.execute('SELECT DISTINCT feed FROM candle_cache')}
        self.assertIn('kraken:Kraken:NEAR/USD',feeds)
        self.assertIn('kraken:Kraken:PF_NEARUSD',feeds)

class CutoverTests(PostgresTestCase):
    def test_database_validator_accepts_perpetual_and_preserves_spot_guards(self):
        import psycopg
        from test_postgres_support import test_dsn
        from pathlib import Path
        with psycopg.connect(test_dsn(),autocommit=True) as db:
            # Reapplying changes neither authorization nor existing validation.
            db.execute(Path('cloud/kraken-futures.sql').read_text(),prepare=False)
            db.execute('SELECT public.dashboard_validate_provider_asset(%s::jsonb)',(json.dumps(ASSET),))
            for invalid in [ASSET|{'symbol':'PF_BTCUSD'},ASSET|{'exchange':'Binance'},
                            ASSET|{'symbol':'NEAR/USD'},ASSET|{'feed_confirmed':False}]:
                with self.assertRaises(psycopg.errors.RaiseException):
                    db.execute('SELECT public.dashboard_validate_provider_asset(%s::jsonb)',(json.dumps(invalid),))
            db.execute('SELECT public.dashboard_validate_provider_asset(%s::jsonb)',
                       (json.dumps(ASSET|{'symbol':'NEAR/USD','timeframes':['15m']}),))

    def test_atomic_revision_and_old_queue_retirement(self):
        from managed_assets import ensure
        from near_futures_cutover import apply
        store=TestStore()
        state=ensure(store,{'assets':[ASSET|dict(symbol='NEAR/USD',timeframes=['15m'])]})
        old=json.dumps({'asset':'NEARUSD','symbol':'kraken:Kraken:NEAR/USD'})
        note=json.dumps({'asset':'NEARUSD','symbol':'NEARUSD','source':'kraken:Kraken:NEAR/USD'})
        with store.connect() as db:
            db.execute("INSERT INTO signals(id,payload,received,status) VALUES('old',%s,0,'pending'),('sent',%s,0,'sent')",(old,old))
            db.execute("INSERT INTO pin_bar_signals VALUES('old',1,%s)",(note,))
            db.execute("INSERT INTO notification_queue(id,text) VALUES('pin-bars:old','old spot alert')")
        with self.assertRaises(ValueError),store.connect() as db:apply(db,state['revision']+1)
        with store.connect() as db:
            result=apply(db,state['revision'])
            self.assertEqual(result['cancelled_old_signals'],1)
            self.assertEqual(result['cancelled_old_notifications'],1)
            self.assertEqual(dict(db.execute('SELECT id,status FROM signals')),{'old':'cancelled','sent':'sent'})
            current=json.loads(db.execute('SELECT payload FROM managed_config').fetchone()[0])
            self.assertEqual(current['assets'][0]['symbol'],'PF_NEARUSD')
            self.assertFalse(apply(db,result['revision'])['changed'])

if __name__=='__main__':unittest.main()
