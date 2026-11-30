"""Scanner/persistence boundaries for optional named candle patterns."""
import json
import unittest
from unittest.mock import patch

from psycopg.types.json import Jsonb
import candle_patterns as engine
from candle_pattern_runtime import delivery_eligible, enrich_context
from dashboard_api import read
from scanner import Candle, prepare_store, scan_once
from platform_app import load_rules
from test_postgres_support import PostgresTestCase, TestStore


def bars(count=64, step=3600000):
    start = 1704067200000
    return [Candle(start+i*step,start+(i+1)*step,100,102,98,101) for i in range(count)]


def event(candles, index, stage='confirmed', identity='one'):
    b = candles[index]
    return dict(strategy=engine.STRATEGY, version=engine.load_rules()['version'],
        source='csv:configured:TEST', symbol='TEST', timeframe='1h', direction='bullish',
        stage=stage, status=stage, setup_id=identity, event_id=identity+':'+stage,
        candle_at=candles[60].start, pattern_at=candles[60].start,
        pattern_closed_at=candles[60].end, confirmed_at=b.end, event_at=b.end,
        confirmation_at=b.end if stage=='confirmed' else None,
        pattern_name='Hammer', pattern_names=['Hammer'], pattern_candles=1,
        setup_type='pullback_continuation', confirmation_kind='pattern_break',
        confirmation_level=102, invalidation_level=98, atr=4,
        context=dict(trend='bullish'), open=100, high=102, low=98, close=101,
        rules=engine.load_rules())


class RuntimeTests(PostgresTestCase):
    def setUp(self):
        self.store=TestStore();prepare_store(self.store)
        self.asset=dict(id='TEST',provider='csv',enabled=True,timeframes=['1h'],
                        scan_strategies=['candle-patterns'])
        self.config=dict(timeframes=['1h'],assets=[self.asset],
                         ma_cross_defaults_applied=True,rsi_pb_defaults_applied=True)
        with self.store.connect() as db:
            db.execute('INSERT INTO managed_config VALUES(1,1,0,%s)',(json.dumps(self.config),))
        self.rules=engine.load_rules();self.candles=bars()

    def route(self):
        with self.store.connect() as db:
            db.execute("INSERT INTO public.telegram_routes VALUES('00000000-0000-0000-0000-000000000002',1,%s)",
                       (Jsonb({'general':'-111','candle-patterns':'-333'}),))

    def scan(self, count, events, **kwargs):
        with patch('candle_patterns.detect',return_value=events):
            return engine.scan(self.store,self.asset,'1h',self.candles[:count],self.rules,
                               self.candles[count-1].end,**kwargs)

    def test_unset_group_records_lifecycle_and_never_replays_history(self):
        self.scan(60,[])
        events=[event(self.candles,60,'candidate'),event(self.candles,61)]
        self.assertEqual(self.scan(62,events)['new_signals'],2)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM notification_queue').fetchone()[0],0)
        self.route()
        self.assertEqual(self.scan(62,events)['new_signals'],0)
        third=event(self.candles,62,identity='two')
        self.assertEqual(self.scan(63,events+[third])['new_signals'],1)
        with self.store.connect() as db:
            queued=db.execute('SELECT id,text FROM notification_queue').fetchall()
            self.assertEqual(len(queued),1)
            self.assertIn('Pattern: Hammer',queued[0][1])
            self.assertTrue(delivery_eligible(db,queued[0][0]))
        result=read(self.store,'/api/candle-patterns')
        self.assertEqual(len(result['signals']),3)
        self.assertEqual({s['stage'] for s in result['signals']},{'candidate','confirmed'})

    def test_nonconfirmed_events_and_catchup_never_queue(self):
        self.route();self.scan(60,[])
        self.scan(62,[event(self.candles,60,'candidate'),event(self.candles,61,'expired')])
        self.scan(63,[event(self.candles,62,identity='catchup')],catchup=True)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM notification_queue').fetchone()[0],0)
            self.assertEqual(db.execute('SELECT count(*) FROM candle_pattern_signals').fetchone()[0],3)

    def test_context_ignores_future_candles_and_other_sources(self):
        from managed_assets import cache_candles
        higher=bars(55,4*3600000)
        cache_candles(self.store,self.asset,'4h',higher)
        signal=event(self.candles,61)|dict(event_at=higher[50].end)
        with self.store.connect() as db:
            value=enrich_context(db,signal,self.asset,self.rules)['higher_timeframe_context']
            self.assertEqual(value['as_of'],higher[50].end)
            self.assertEqual(value['bars'],51)
            missing=enrich_context(db,signal,self.asset|dict(symbol='OTHER'),self.rules)
            self.assertEqual(missing['higher_timeframe_context']['trend'],'unavailable')
            stale=enrich_context(db,signal|dict(event_at=higher[-1].end+9*3600000),self.asset,self.rules)
            self.assertEqual(stale['higher_timeframe_context']['trend'],'unavailable')

    def test_scanner_optin_closed_candles_and_revision_baseline(self):
        self.route()
        def detect(closed,*args):
            return [event(self.candles,61)] if closed[-1].end>=self.candles[61].end else []
        with patch('scanner.read_csv',return_value=self.candles),patch('candle_patterns.detect',side_effect=detect):
            first=scan_once(self.store,self.config,load_rules(),self.candles[60].end)
            self.assertEqual(first[0]['candle_patterns']['status'],'baseline set')
            second=scan_once(self.store,self.config,load_rules(),self.candles[61].end)
            self.assertEqual(second[0]['candle_patterns']['new_signals'],1)
            waiting=scan_once(self.store,self.config,load_rules(),self.candles[61].end+1)
            self.assertEqual(waiting[0]['candle_patterns']['new_signals'],0)
            with self.store.connect() as db:
                key=db.execute('SELECT id FROM notification_queue').fetchone()[0]
                self.assertTrue(delivery_eligible(db,key))
                db.execute('UPDATE managed_config SET revision=2')
                self.assertFalse(delivery_eligible(db,key))
            third=scan_once(self.store,self.config,load_rules(),self.candles[62].end)
            self.assertEqual(third[0]['candle_patterns']['status'],'baseline set')
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM notification_queue').fetchone()[0],1)

    def test_pending_setups_never_advance_on_another_timeframe(self):
        from test_candle_patterns import hammer, append
        candles=hammer()
        for frame in ('1h','4h'):
            engine.scan(self.store,self.asset,frame,candles[:-1],self.rules,candles[-2].end)
        engine.scan(self.store,self.asset,'4h',candles,self.rules,candles[-1].end)
        future=append(candles,120.5,121.3,119.4,121)
        # Suppress fresh 1h detections: this poll must not touch the saved 4h setup.
        with patch('candle_patterns.detect',return_value=[]):
            engine.scan(self.store,self.asset,'1h',future,self.rules,future[-1].end)
        with self.store.connect() as db:
            values=[json.loads(row[0]) for row in db.execute('SELECT payload FROM candle_pattern_signals')]
            self.assertEqual([(s['timeframe'],s['stage']) for s in values],[('4h','candidate')])
        engine.scan(self.store,self.asset,'4h',future,self.rules,future[-1].end)
        with self.store.connect() as db:
            values=[json.loads(row[0]) for row in db.execute('SELECT payload FROM candle_pattern_signals')]
            self.assertEqual({(s['timeframe'],s['stage']) for s in values},{('4h','candidate'),('4h','confirmed')})

    def test_unsupported_pattern_only_frames_make_no_provider_requests(self):
        config=self.config|dict(assets=[self.asset|dict(timeframes=['daily','15m'])])
        with self.store.connect() as db:
            db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
        with patch('scanner.read_csv') as fetch:
            scan_once(self.store,config,load_rules(),self.candles[-1].end)
        fetch.assert_not_called()

    def test_strategy_not_default_and_unsupported_frames_disabled(self):
        from managed_assets import SCAN_STRATEGIES, validate_asset
        self.assertNotIn('candle-patterns',SCAN_STRATEGIES)
        validate_asset(self.asset)
        self.assertEqual(engine.scan(self.store,self.asset,'15m',self.candles,self.rules,0)['status'],'disabled')

    def seed_real_hammer(self):
        """Persist a genuinely detected setup after an observation baseline."""
        from test_candle_patterns import hammer
        candles=hammer()
        baseline=engine.scan(self.store,self.asset,'1h',candles[:-1],self.rules,candles[-2].end)
        self.assertEqual(baseline['status'],'baseline set')
        self.assertEqual(baseline['new_signals'],0)
        result=engine.scan(self.store,self.asset,'1h',candles,self.rules,candles[-1].end)
        self.assertEqual(result['new_signals'],1)
        with self.store.connect() as db:
            rows=db.execute('SELECT payload FROM candle_pattern_signals').fetchall()
        self.assertEqual(len(rows),1)
        candidate=json.loads(rows[0][0])
        self.assertEqual(candidate['stage'],'candidate')
        self.assertEqual(candidate['pattern_names'],['Hammer'])
        return candles,candidate

    def test_real_pending_setup_keeps_frozen_evidence_after_window_shift(self):
        from test_candle_patterns import append
        self.route()
        candles,candidate=self.seed_real_hammer()
        future=append(candles,120.5,121.3,119.4,121)
        rolling=future[8:]
        # Re-seeding indicators really changes this fixture. Persistence must
        # resolve the saved evidence, rather than accept the recalculated one.
        refitted=next(s for s in engine.detect(rolling,self.rules,candidate['source'],'TEST','1h')
                      if s['setup_id']==candidate['setup_id'] and s['stage']=='candidate')
        self.assertNotEqual(refitted['atr'],candidate['atr'])
        self.assertNotEqual(refitted['context']['fast_ema'],candidate['context']['fast_ema'])
        result=engine.scan(self.store,self.asset,'1h',rolling,self.rules,rolling[-1].end)
        self.assertEqual(result['new_signals'],1)
        with self.store.connect() as db:
            signals=[json.loads(row[0]) for row in db.execute('SELECT payload FROM candle_pattern_signals')]
            confirmed=next(s for s in signals if s['stage']=='confirmed')
            self.assertEqual(len(signals),2)
            for field in ('setup_id','atr','context','confirmation_level','invalidation_level','pattern_closed_at'):
                self.assertEqual(confirmed[field],candidate[field],field)
            self.assertEqual(confirmed['confirmation_at'],future[-1].end)
            queued=db.execute('SELECT id,text FROM notification_queue').fetchall()
            self.assertEqual(len(queued),1)
            self.assertIn('Pattern: Hammer',queued[0][1])
            self.assertTrue(delivery_eligible(db,queued[0][0]))
        # Both another poll and a new process/store retain the terminal event.
        restarted=TestStore()
        self.assertEqual(engine.scan(restarted,self.asset,'1h',rolling,self.rules,rolling[-1].end)['new_signals'],0)
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM notification_queue').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT count(*) FROM candle_pattern_signals').fetchone()[0],2)

    def test_real_shifted_pending_setup_invalidates_before_confirmation(self):
        from test_candle_patterns import append
        self.route()
        candles,candidate=self.seed_real_hammer()
        invalid=append(candles,120.5,122,116,121)
        self.assertEqual(engine.scan(self.store,self.asset,'1h',invalid[8:],self.rules,invalid[-1].end)['new_signals'],1)
        later=append(invalid,121,125,120,124)
        engine.scan(self.store,self.asset,'1h',later[9:],self.rules,later[-1].end)
        with self.store.connect() as db:
            signals=[json.loads(row[0]) for row in db.execute('SELECT payload FROM candle_pattern_signals')]
            lifecycle=[s for s in signals if s['setup_id']==candidate['setup_id']]
            self.assertEqual({s['stage'] for s in lifecycle},{'candidate','invalidated'})
            self.assertEqual(len(lifecycle),2)
            terminal=next(s for s in lifecycle if s['stage']=='invalidated')
            self.assertEqual(terminal['event_at'],invalid[-1].end)
            self.assertEqual(terminal['atr'],candidate['atr'])
            self.assertEqual(terminal['context'],candidate['context'])
            self.assertEqual(db.execute('SELECT count(*) FROM notification_queue').fetchone()[0],0)

    def test_real_pending_setup_expires_across_shifted_polls(self):
        from test_candle_patterns import append
        self.route()
        candles,candidate=self.seed_real_hammer()
        for elapsed in range(1,4):
            candles=append(candles,119.8,120.5,119,120)
            result=engine.scan(self.store,self.asset,'1h',candles[-52:],self.rules,candles[-1].end)
            self.assertEqual(result['new_signals'],int(elapsed==3))
        expired_at=candles[-1].end
        later=append(candles,120,122.2,119.5,122)
        engine.scan(self.store,self.asset,'1h',later[-52:],self.rules,later[-1].end)
        with self.store.connect() as db:
            signals=[json.loads(row[0]) for row in db.execute('SELECT payload FROM candle_pattern_signals')]
            lifecycle=[s for s in signals if s['setup_id']==candidate['setup_id']]
            self.assertEqual({s['stage'] for s in lifecycle},{'candidate','expired'})
            self.assertEqual(len(lifecycle),2)
            terminal=next(s for s in lifecycle if s['stage']=='expired')
            self.assertEqual(terminal['event_at'],expired_at)
            self.assertEqual(terminal['confirmation_level'],candidate['confirmation_level'])
            self.assertEqual(terminal['context'],candidate['context'])
            self.assertEqual(db.execute('SELECT count(*) FROM notification_queue').fetchone()[0],0)

    def test_delivery_eligibility_uses_inherited_frames_and_explicit_override(self):
        inherited={key:value for key,value in self.asset.items() if key!='timeframes'}
        config=self.config|dict(assets=[inherited],timeframes=['1h'])
        signal=event(self.candles,61)
        with self.store.connect() as db:
            db.execute('INSERT INTO candle_pattern_signals VALUES(%s,%s,%s)',
                       ('inherited',signal['confirmed_at'],json.dumps(signal)))
            db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
            self.assertTrue(delivery_eligible(db,'candle-patterns:inherited'))
            config['timeframes']=['4h']
            db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
            self.assertFalse(delivery_eligible(db,'candle-patterns:inherited'))
            config['timeframes']=['1h']
            config['assets']=[inherited|dict(timeframes=['4h'])]
            db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
            self.assertFalse(delivery_eligible(db,'candle-patterns:inherited'))
            config['assets']=[inherited|dict(timeframes=['1h'],enabled=False)]
            db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
            self.assertFalse(delivery_eligible(db,'candle-patterns:inherited'))

    def test_delivery_eligibility_accepts_only_enabled_exact_alpaca_fallback(self):
        from managed_assets import for_timeframe
        from candle_pattern_runtime import source_for
        asset=self.asset|dict(provider='twelvedata',symbol='AAPL',exchange='NASDAQ',
                             market='stock',feed_confirmed=True)
        config=self.config|dict(assets=[asset])
        with patch.dict('os.environ',{'ALPACA_DATA_FEED':'sip'}):
            signal=event(self.candles,61)|dict(source=source_for(for_timeframe(asset | dict(provider='alpaca'), '1h')))
            with self.store.connect() as db:
                db.execute('INSERT INTO candle_pattern_signals VALUES(%s,%s,%s)',
                           ('fallback',signal['confirmed_at'],json.dumps(signal)))
                db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
                self.assertTrue(delivery_eligible(db,'candle-patterns:fallback'))
                config['alpaca_rate_limit_fallback']=False
                db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
                self.assertFalse(delivery_eligible(db,'candle-patterns:fallback'))
                config['alpaca_rate_limit_fallback']=True
                config['assets']=[asset|dict(symbol='MSFT')]
                db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
                self.assertFalse(delivery_eligible(db,'candle-patterns:fallback'))
                config['assets']=[asset|dict(feed_confirmed=False)]
                db.execute('UPDATE managed_config SET payload=%s',(json.dumps(config),))
                self.assertFalse(delivery_eligible(db,'candle-patterns:fallback'))


if __name__=='__main__':unittest.main()
