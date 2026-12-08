import unittest
from unittest.mock import patch, Mock
from scanner import Candle
from platform_app import load_rules
from test_postgres_support import PostgresTestCase, TestStore
import alert_followups as f

P = 300_000
BASE = 1_800_000_000_000
ASSET = dict(id='TEST', provider='kraken', exchange='Kraken', symbol='TEST/USD', market='crypto')


def track(kind='rsi', direction='bullish', **payload):
    return dict(kind=kind, direction=direction, cursor_at=BASE,
                payload=dict(asset=ASSET, reference=100, parent_at=BASE, low=98, high=102) | payload)


def bar(n=0, low=99.5, high=100.2, close=100):
    return Candle(BASE+n*P, BASE+(n+1)*P, 100, high, low, close)


def signal(at=BASE, timeframe='1h', direction='bullish'):
    return dict(symbol='kraken:Kraken:TEST/USD',pivot2=at-P,timeframe=timeframe, direction=direction, confirmed_at=at,
                price2=100, signal_status='provisional', alert_timing='pivot_close',
                close=100, low=98, high=102)


class Boundaries(unittest.TestCase):
    def test_favorable_edges_both_directions(self):
        for direction in ('bullish','bearish'):
            t=track(direction=direction)
            edge=bar(high=100.5,low=99.5)
            self.assertIsNone(f.cancellation(t,edge))
            crossed=bar(high=100.500001) if direction=='bullish' else bar(low=99.499999)
            self.assertIn('favorable',f.cancellation(t,crossed))

    def test_rsi_adverse_edge_inclusive(self):
        self.assertIn('adverse',f.cancellation(track(),bar(low=99)))
        self.assertIn('adverse',f.cancellation(track(direction='bearish'),bar(high=101)))
        self.assertIsNone(f.cancellation(track(),bar(low=99.00001)))
        self.assertIsNone(f.cancellation(track(direction='bearish'),bar(high=100.99999)))

    def test_pinbar_wick_and_exact_close_stay_active(self):
        self.assertIsNone(f.cancellation(track('pin-bars'),bar(low=97,close=98)))
        self.assertIsNone(f.cancellation(track('pin-bars','bearish'),bar(high=103,close=102)))
        self.assertIn('wick',f.cancellation(track('pin-bars'),bar(low=97,close=97.9)))
        self.assertIn('wick',f.cancellation(track('pin-bars','bearish'),bar(high=103,close=102.1)))

    def test_cancellation_before_divergence(self):
        s=signal(BASE+P)
        self.assertEqual(f.evaluate(track(),[bar(low=99)],[s])['status'],'cancelled')
        self.assertEqual(f.evaluate(track(),[bar()],[s])['status'],'triggered')
        self.assertEqual(f.evaluate(track(),[bar()],[s | dict(direction='bearish')])['status'],'active')

    def test_recovery_does_not_undo_crossing(self):
        result=f.evaluate(track(),[bar(high=100.6),bar(1)],[signal(BASE+2*P)])
        self.assertEqual(result['status'],'cancelled')
        self.assertEqual(result['cursor_at'],BASE+P)

    def test_gap_blocks_later_signal_and_preserves_cursor(self):
        result=f.evaluate(track(),[bar(1)],[signal(BASE+2*P)])
        self.assertEqual(result['status'],'active')
        self.assertEqual(result['cursor_at'],BASE)
        self.assertIn('Missing',result['reason'])

    def test_parent_time_never_triggers(self):
        self.assertEqual(f.evaluate(track(),[bar(-1)],[signal(BASE)])['status'],'active')

    def test_stock_overnight_gap_is_allowed_but_missing_session_is_not(self):
        from scanner import timestamp
        a=ASSET | dict(market='stock')
        self.assertFalse(f.missing_between(a,timestamp('2026-12-07T21:00:00Z'),timestamp('2026-12-08T14:30:00Z')))
        self.assertTrue(f.missing_between(a,timestamp('2026-12-08T14:30:00Z'),timestamp('2026-12-08T14:35:00Z')))


class Persistence(PostgresTestCase):
    def setUp(self):
        self.store=TestStore()
        with self.store.connect() as db:
            db.execute("INSERT INTO alert_followup_routes(kind,chat,enabled,enrolled_at) VALUES('rsi','-5110493015',true,0),('pin-bars','-5446773708',true,0)")
        self.rules=load_rules()
        self.candles=[bar(i) for i in range(-70,1)]

    def register(self,kind='rsi',s=None):
        with self.store.connect() as db:
            f.register(db,kind,s or signal(),ASSET)

    def rows(self):
        with self.store.connect() as db:
            return db.execute('SELECT id,status,cursor_at,reason FROM alert_followup_tracks ORDER BY id').fetchall()

    def process(self,signal_value=None,candles=None):
        with patch('scanner.detect',return_value=[signal_value or signal(BASE+P)]) as detect:
            f.process(self.store,[r[0] for r in self.rows()],candles or self.candles,self.rules,BASE+P)
            self.assertEqual(detect.call_args.args[1]['rsi_period'],3)
            self.assertTrue(detect.call_args.kwargs['provisional'])

    def test_parent_dedup_and_eligibility(self):
        self.register();self.register()
        self.register(s=signal(timeframe='daily'))
        self.register(s=signal() | dict(signal_status='confirmed'))
        self.register('rsi-pb')
        self.assertEqual(len(self.rows()),1)
        with self.store.connect() as db:
            db.execute("UPDATE alert_followup_routes SET enabled=false")
        self.register(s=signal(timeframe='4h'))
        self.assertEqual(len(self.rows()),1)

    def test_enrollment_no_history(self):
        with self.store.connect() as db:
            db.execute('UPDATE alert_followup_routes SET enrolled_at=%s',(BASE+1,))
        self.register()
        self.assertFalse(self.rows())

    def test_combined_parents_one_queue_and_restart_no_repeat(self):
        self.register(); self.register(s=signal(timeframe='4h'))
        self.process()
        self.assertEqual([r[1] for r in self.rows()],['triggered','triggered'])
        self.store=TestStore()
        f.process(self.store,[r[0] for r in self.rows()],self.candles,self.rules,BASE+2*P)
        with self.store.connect() as db:
            notes=db.execute('SELECT id,text FROM notification_queue').fetchall()
        self.assertEqual(len(notes),1)
        self.assertIn('1h',notes[0][1]);self.assertIn('4h',notes[0][1])

    def test_separate_groups_and_no_general_fallback(self):
        self.register();self.register('pin-bars');self.process()
        with self.store.connect() as db:
            events=db.execute('SELECT event,chat,general FROM telegram_event_routes ORDER BY chat').fetchall()
        self.assertEqual({r[1] for r in events},{'-5110493015','-5446773708'})
        from telegram_routing import deliver_routed
        for event,chat,general in events:
            self.assertEqual(general,'')
            with patch('telegram_delivery.deliver',return_value='sent') as send, patch('telegram_routing.select') as shared_route:
                result=deliver_routed(self.store,'fake','wrong','text',event,Mock())
                self.assertEqual(result,'sent');self.assertEqual(send.call_args.args[2],chat)
                shared_route.assert_not_called()
        with self.store.connect() as db:
            db.execute('UPDATE alert_followup_routes SET enabled=false')
        with patch('telegram_delivery.deliver') as send:
            self.assertEqual(f.deliver(self.store,'fake','text',events[0][0],Mock()),'suppressed')
            send.assert_not_called()

    def test_disabled_or_changed_route_cancels(self):
        self.register()
        with self.store.connect() as db:
            db.execute("UPDATE alert_followup_routes SET chat='-123'")
        self.process()
        self.assertEqual(self.rows()[0][1],'cancelled')

    def test_transaction_rolls_back_tracker_and_queue_together(self):
        self.register()
        with patch('alert_followups.message',side_effect=ValueError('synthetic render error')):
            with self.assertRaises(ValueError):self.process()
        self.assertEqual(self.rows()[0][1],'active')
        with self.store.connect() as db:
            self.assertEqual(db.execute('SELECT count(*) FROM notification_queue').fetchone()[0],0)

    def test_gap_then_backfill(self):
        self.register()
        self.process(candles=[bar(i) for i in range(-70,0)]+[bar(1)])
        self.assertEqual(self.rows()[0][2],BASE)
        self.process()
        self.assertEqual(self.rows()[0][1],'triggered')

    def test_provider_failure_is_visible_and_no_fallback(self):
        self.register()
        with patch('alert_followups.fetch',side_effect=ValueError('private URL')) as fetch:
            coverage=f.run_due(self.store,self.rules,BASE+P)
        self.assertEqual(coverage[0]['status'],'unavailable')
        self.assertNotIn('private',str(coverage))
        self.assertEqual(self.rows()[0][1],'active')
        fetch.assert_called_once_with(ASSET)

    def test_actual_rsi3_detector_creates_followup(self):
        from test_scanner import fixture
        source=fixture()
        candles=[Candle(BASE+(i-256)*P, BASE+(i-255)*P,
            100+(c.open-100)*.01, 100+(c.high-100)*.01,
            100+(c.low-100)*.01, 100+(c.close-100)*.01) for i,c in enumerate(source[:257])]
        self.register()
        f.process(self.store,[r[0] for r in self.rows()],candles,self.rules,BASE+P)
        self.assertEqual(self.rows()[0][1],'triggered')

    def test_live_rsi_insert_registers_but_catchup_does_not(self):
        parent=signal() | dict(symbol='kraken:Kraken:TEST/USD',pivot1=BASE-2*P,pivot2=BASE-P,rules=load_rules())
        self.store.insert(parent,followup_asset=ASSET)
        self.assertEqual(len(self.rows()),1)
        self.store.insert(parent | dict(pivot2=BASE,confirmed_at=BASE+P),
                          delivery_status='summarized',followup_asset=ASSET)
        self.assertEqual(len(self.rows()),1)

    def test_pinbar_baseline_and_live_hook(self):
        import pin_bars
        from test_pin_bars import bars
        candles=bars()
        pin_bars.scan(self.store,ASSET,'4h',candles[:-1],pin_bars.load_rules(),candles[-1].end)
        self.assertFalse(self.rows())
        pin_bars.scan(self.store,ASSET,'4h',candles,pin_bars.load_rules(),candles[-1].end)
        self.assertEqual(len(self.rows()),1)

    def test_incomplete_candle_only_cancels_price_thresholds(self):
        self.register();self.register('pin-bars')
        active=bar(0,low=97,close=97.5)
        f.process(self.store,[r[0] for r in self.rows()],self.candles[:-1],self.rules,BASE+P//2,observed=[active])
        with self.store.connect() as db:
            states=dict(db.execute('SELECT kind,status FROM alert_followup_tracks').fetchall())
        self.assertEqual(states,{'rsi':'cancelled','pin-bars':'active'})

    def test_short_history_still_cancels(self):
        self.register()
        f.process(self.store,[r[0] for r in self.rows()],[bar(low=99)],self.rules,BASE+P)
        self.assertEqual(self.rows()[0][1],'cancelled')

    def test_malformed_timeframe_rejected(self):
        self.register()
        with self.assertRaises(ValueError):
            f.process(self.store,[r[0] for r in self.rows()],
                [Candle(BASE,BASE+2*P,100,100.2,99.5,100)],self.rules,BASE+2*P)
        self.assertEqual(self.rows()[0][2],BASE)

    def test_hidden_parent_does_not_enroll(self):
        self.register(s=signal() | dict(divergence_type='hidden'))
        self.assertFalse(self.rows())

    def test_missing_warmup_keeps_cursor_for_backfill(self):
        self.register()
        f.process(self.store,[r[0] for r in self.rows()],[bar()],self.rules,BASE+P)
        self.assertEqual(self.rows()[0][2],BASE)
        self.assertIn('Insufficient',self.rows()[0][3])
        self.process()
        self.assertEqual(self.rows()[0][1],'triggered')

    def test_original_link_and_many_parents_fit_telegram(self):
        self.register();self.process()
        t=track() | dict(id='test',source='kraken:Kraken:TEST/USD')
        t['payload']['timeframe']='1h'
        text=f.message([t]*100,signal(BASE+P),{'test':'https://t.me/c/123/456'})
        self.assertIn('https://t.me/c/123/456',text)
        self.assertIn('90 earlier parents',text)
        self.assertLess(len(text),4096)


if __name__=='__main__':unittest.main()
