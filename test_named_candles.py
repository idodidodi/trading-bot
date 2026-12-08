"""Offline geometry and disposable-database integration for the new engine."""
import copy
import json
from dataclasses import dataclass, replace
from unittest import TestCase
from unittest.mock import patch

from psycopg.types.json import Jsonb
import named_candles as engine

from test_postgres_support import PostgresTestCase, TestStore
from scanner import prepare_store, scan_once
from platform_app import load_rules
from managed_assets import cache_candles


START = 1704067200000
STEP = 3600000

@dataclass(frozen=True)
class Candle:
    start: int
    end: int
    open: float
    high: float
    low: float
    close: float

def history(count=58):
    wave = [0, 2, 4, 5, 4, 2, 0, -1, 0, 1]
    result = []
    for i in range(count):
        price = 100 + i // 10 * 4 + wave[i % 10]
        result.append(Candle(START + i * STEP, START + (i + 1) * STEP,
                             price - .2, price + .4, price - .4, price))
    return result

def append(bars, opening, high, low, close):
    start = bars[-1].end
    return bars + [Candle(start, start + STEP, opening, high, low, close)]

def mirror(bars):
    return [replace(b, open=300 - b.open, high=300 - b.low,
                    low=300 - b.high, close=300 - b.close) for b in bars]

def hammer():
    return append(history(), 119.5, 120.6, 117, 120.5)


def higher_for(bars):
    higher = history(58)
    end = bars[-1].end
    return [replace(b, start=end-(len(higher)-i)*4*STEP,
                    end=end-(len(higher)-i-1)*4*STEP) for i,b in enumerate(higher)]


class DetectionTests(TestCase):
    def setUp(self):
        self.rules = engine.load_rules()

    def detect(self, bars, higher=None):
        return engine.detect(bars,self.rules,'csv:configured:NEAR/USD','NEARUSD','1h',
                             higher_for(bars) if higher is None else higher)

    def test_immediate_close_and_mirrored_trend(self):
        for transform,name,direction in [(lambda x:x,'Hammer','bullish'),(mirror,'Shooting Star','bearish')]:
            bars = transform(hammer())
            signals = self.detect(bars,transform(higher_for(hammer())))
            self.assertEqual(len(signals),1)
            s=signals[0]
            self.assertEqual(s['pattern_names'],[name])
            self.assertEqual(s['direction'],direction)
            self.assertEqual(s['confirmed_at'],bars[-1].end)
            self.assertEqual(s['pattern_closed_at'],s['confirmed_at'])
            self.assertIn('Strategy: Named Candles',engine.message(s))
            self.assertIn(engine.EXPLANATIONS[name],engine.message(s))
            self.assertNotIn(engine.EXPLANATIONS[name],engine.message(s,False))

    def test_missing_opposite_stale_future_context_fail_closed(self):
        bars=hammer();higher=higher_for(bars)
        for bad in ([],mirror(higher),higher[:-1],[replace(b,start=b.start+300*STEP,end=b.end+300*STEP) for b in higher]):
            self.assertEqual(self.detect(bars,bad),[])

    def test_doge_is_enabled_other_assets_are_not(self):
        bars=hammer()
        signals=engine.detect(bars,self.rules,'kraken:Kraken:DOGE/USD','DOGEUSD','1h',higher_for(bars))
        self.assertEqual(len(signals),1)
        self.assertEqual(signals[0]['symbol'],'DOGEUSD')
        for asset in ('NEARUSD','DOGEUSD'):
            self.assertTrue(engine.enabled(dict(id=asset)))
            self.assertFalse(engine.enabled(dict(id=asset,enabled=False)))
        self.assertFalse(engine.enabled(dict(id='BTCUSD')))

    def test_prefix_causality_and_broken_structure(self):
        bars=hammer();higher=higher_for(bars);expected=self.detect(bars,higher)
        future=append(bars,120,140,90,100)
        self.assertEqual([s for s in self.detect(future,higher) if s['candle_at']==bars[-1].start],expected)
        broken=bars[:-1]+[replace(bars[-1],low=110)]
        self.assertEqual(self.detect(broken,higher),[])
        self.assertEqual(engine.detect(bars,self.rules,'x','BTCUSD','1h',higher),[])

    def test_directional_doji_and_ordinary_doji(self):
        bars=hammer();b=bars[-1]
        dragon=replace(b,open=120.4,close=120.5)
        self.assertEqual(engine._pin(dragon,self.rules,True),'bullish')
        gravestone=mirror([dragon])[0]
        self.assertEqual(engine._pin(gravestone,self.rules,True),'bearish')
        self.assertIsNone(engine._pin(replace(b,open=119,close=119),self.rules,True))
        signals=self.detect(bars[:-1]+[dragon])
        self.assertEqual(signals[-1]['pattern_names'],['Dragonfly Doji'])

    def test_all_combinations_and_stars_qualify_at_final_close(self):
        b=history()
        fixtures=[
            ('Pin Bar + Inside Bar',append(hammer(),120,120.4,119.8,120.2)),
            ('Inside Pin Bar',b[:-1]+[replace(b[-1],high=121,low=116)]+hammer()[-1:]),
            ('Fakey with Pin Bar',append(append(append(b,120,121,118,118.9),118.9,120,118.5,118.7),119.5,120.6,117,120.5)),
            ('Morning Star (gapless)',append(append(append(b,120,120.2,117.8,118),117.8,118,117.2,117.6),117.7,120,117.5,119.5)),
        ]
        for name,bars in fixtures:
            for bearish in (False,True):
                with self.subTest(name=name,bearish=bearish):
                    transform=mirror if bearish else lambda x:x
                    signals=self.detect(transform(bars),transform(higher_for(bars)))
                    final=[s for s in signals if s['confirmed_at']==bars[-1].end]
                    expected='Evening Star (gapless)' if bearish and name=='Morning Star (gapless)' else name
                    self.assertEqual(len(final),1)
                    self.assertIn(expected,final[0]['pattern_names'])
                    self.assertEqual(final[0]['pattern_closed_at'],bars[-1].end)

    def test_combinations_and_stars_geometry(self):
        bars=hammer()
        combo=append(bars,120,120.4,119.8,120.2)
        self.assertIn('Pin Bar + Inside Bar',[s[0] for s in engine.shapes(combo,len(combo)-1,self.rules)])
        inside=bars[:-2]+[replace(bars[-2],high=122,low=116)]+bars[-1:]
        self.assertIn('Inside Pin Bar',[s[0] for s in engine.shapes(inside,len(inside)-1,self.rules)])
        fakey=append(append(append(history(),120,121,118,119.5),119.5,120,118.5,119),119.5,120.6,117,120.5)
        self.assertIn('Fakey with Pin Bar',[s[0] for s in engine.shapes(fakey,len(fakey)-1,self.rules)])
        star=append(append(append(history(),120,120.2,117.8,118),117.8,118,117.2,117.6),117.7,120,117.5,119.5)
        self.assertIn('Morning Star (gapless)',[s[0] for s in engine.shapes(star,len(star)-1,self.rules)])
        self.assertIn('Evening Star (gapless)',[s[0] for s in engine.shapes(mirror(star),len(star)-1,self.rules)])


class RuntimeTests(PostgresTestCase):
    def setUp(self):
        self.store=TestStore();prepare_store(self.store)
        self.asset=dict(id='NEARUSD',symbol='NEAR/USD',provider='csv',market='crypto',enabled=True,
                        timeframes=['1h'],scan_strategies=['pin-bars'])
        self.config=dict(timeframes=['1h'],assets=[self.asset],ma_cross_defaults_applied=True,rsi_pb_defaults_applied=True)
        self.bars=hammer();self.higher=higher_for(self.bars);self.rules=engine.load_rules()
        with self.store.connect() as db:
            db.execute('INSERT INTO managed_config VALUES(1,1,0,%s)',(json.dumps(self.config),))
            db.execute("INSERT INTO public.telegram_routes VALUES('00000000-0000-0000-0000-000000000002',1,%s)",
                       (Jsonb({'crypto.pin-bars':'-333','general':'-111'}),))
        cache_candles(self.store,self.asset,'4h',self.higher)

    def scan(self,bars,now=None,**kwargs):
        return engine.scan(self.store,self.asset,'1h',bars,self.rules,now or bars[-1].end,1,**kwargs)

    def queued(self):
        with self.store.connect() as db:
            return db.execute('SELECT id,text FROM notification_queue').fetchall()

    def test_baseline_then_close_once_and_delivery(self):
        self.assertEqual(self.scan(self.bars[:-1])['status'],'baseline set')
        self.assertEqual(self.scan(self.bars,self.bars[-1].end-1)['new_signals'],0)
        self.assertEqual(self.scan(self.bars)['new_signals'],1)
        self.assertEqual(self.scan(self.bars)['new_signals'],0)
        key,text=self.queued()[0]
        self.assertTrue(key.startswith('named-candles:'))
        with self.store.connect() as db:
            self.assertTrue(engine.delivery_eligible(db,key))
        from telegram_routing import deliver_routed
        with patch('telegram_delivery.deliver',return_value='sent') as delivery:
            self.assertEqual(deliver_routed(self.store,'token','-111',text,'notification:'+key,lambda *a:None,notification_key=key),'sent')
            self.assertEqual(delivery.call_args.args[2],'-333')
        self.assertIn('Pattern: Hammer',text)

    def test_duplicate_only_suppresses_new_strategy(self):
        self.scan(self.bars[:-1])
        signal=engine.detect(self.bars,self.rules,'csv:configured:NEAR/USD','NEARUSD','1h',self.higher)[0]
        old=signal | dict(strategy='pin-bars')
        with self.store.connect() as db:
            db.execute('INSERT INTO pin_bar_signals VALUES(%s,%s,%s)',('old',old['confirmed_at'],json.dumps(old)))
            db.execute('INSERT INTO notification_queue(id,text) VALUES(%s,%s)',('pin-bars:old','existing alert'))
        result=self.scan(self.bars)
        self.assertEqual(result['suppressed_duplicates'],1)
        self.assertEqual(self.queued(),[('pin-bars:old','existing alert')])
        with self.store.connect() as db:
            self.assertEqual(json.loads(db.execute('SELECT payload FROM pin_bar_signals WHERE id=%s',('old',)).fetchone()[0]),old)

    def test_catchup_and_disabled_and_different_feed(self):
        self.scan(self.bars[:-1]);self.scan(self.bars,catchup=True)
        self.assertEqual(self.queued(),[])
        self.assertEqual(engine.scan(self.store,self.asset|dict(named_candles_enabled=False),'1h',self.bars,self.rules,self.bars[-1].end)['status'],'disabled')
        asset=self.asset|dict(_named_context_asset=self.asset|dict(symbol='OTHER'))
        self.assertEqual(engine.scan(self.store,asset,'1h',self.bars,self.rules,self.bars[-1].end)['status'],'unavailable')

    def test_retry_rechecks_new_duplicate_and_config(self):
        self.scan(self.bars[:-1]);self.scan(self.bars);key=self.queued()[0][0]
        with self.store.connect() as db:
            signal=json.loads(db.execute('SELECT payload FROM named_candle_signals').fetchone()[0])
            old=signal|dict(strategy='bb-pin-bars')
            db.execute('INSERT INTO bb_pin_bar_signals VALUES(%s,%s,%s)',('late',old['confirmed_at'],json.dumps(old)))
            self.assertFalse(engine.delivery_eligible(db,key))

    def test_route_change_and_optout_suppress_only_new_delivery(self):
        from telegram_routing import deliver_routed
        self.scan(self.bars[:-1]);self.scan(self.bars)
        key,text=self.queued()[0]
        with self.store.connect() as db:
            db.execute("UPDATE public.telegram_routes SET routes=%s WHERE installation='00000000-0000-0000-0000-000000000002'",
                       (Jsonb({'crypto.pin-bars':'-444','general':'-111'}),))
        with patch('telegram_delivery.deliver') as send:
            self.assertEqual(deliver_routed(self.store,'token','-111',text,'notification:'+key,lambda *a:None,notification_key=key),'suppressed')
            send.assert_not_called()
        disabled=copy.deepcopy(self.config)
        disabled['assets'][0]['named_candles_enabled']=False
        with self.store.connect() as db:
            db.execute('UPDATE managed_config SET payload=%s',(json.dumps(disabled),))
            self.assertFalse(engine.delivery_eligible(db,key))

    def test_scanner_context_frames_do_not_enable_old_strategies(self):
        calls=[]
        def fetch(asset,frame):
            calls.append(frame)
            return self.bars
        with patch('scanner.read_csv',side_effect=fetch),patch('pin_bars.scan',return_value=dict(status='scanned')) as old,patch('named_candles.scan',return_value=dict(status='scanned')) as new:
            scan_once(self.store,self.config,load_rules(),self.bars[-1].end)
        self.assertEqual(calls,['daily','4h','1h'])
        self.assertEqual([c.args[2] for c in old.call_args_list],['1h'])
        self.assertEqual([c.args[2] for c in new.call_args_list],['4h','1h'])
