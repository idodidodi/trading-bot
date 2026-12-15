import json
import unittest
from unittest.mock import Mock, patch

import strk_volume as sv
from test_postgres_support import PostgresTestCase, TestStore, test_dsn as database_url
import psycopg


HOUR = 1800000000


def candles(minute=10):
    start = HOUR - sv.HISTORY * 3600
    rows = []
    for i in range(sv.HISTORY * 12 + minute // 5):
        price = 100 + i // 12
        rows.append(dict(time=(start + 300*i)*1000, open=price, high=price+1,
                         low=price-1, close=price, volume=10))
    rows[-1].update(high=503, close=503, volume=150)
    return rows


class Strategy(unittest.TestCase):
    def test_checkpoints(self):
        for minute in (10, 15):
            signal = sv.evaluate(candles(minute), HOUR + minute * 60)
            self.assertEqual(signal['volume_avg_20'], 2*minute)
            self.assertEqual(signal['acceleration'], 15)
            self.assertEqual(signal['hour_end'], HOUR+3600)
            self.assertEqual(signal['expires_at'], signal['checkpoint']+300)
            self.assertEqual(signal['atr14'], 2)
            self.assertAlmostEqual(signal['risk_fraction'], 1/503)
            self.assertIn('TEST', sv.message(signal))

    def test_bad_data(self):
        rows = candles()
        for changed in [rows[:-1], rows[1:], rows + [rows[-1]],
                        rows[:-1]+[dict(rows[-1], volume='nan')],
                        rows[:-1]+[dict(rows[-1], low=550)]]:
            with self.assertRaises(ValueError):
                sv.evaluate(changed, HOUR+600)
        with self.assertRaises(ValueError):
            sv.evaluate(rows, HOUR+420)

    def test_qualification(self):
        for before, last in [(10, 89), (100, 120), (0, 150)]:
            rows = candles()
            rows[-2]['volume'], rows[-1]['volume'] = before, last
            self.assertIsNone(sv.evaluate(rows, HOUR+600))
        rows = candles()
        rows[-1]['close'] = 501
        self.assertIsNone(sv.evaluate(rows, HOUR+600))
        rows = candles()
        for j in range(1, 12):
            rows[-2-j*12]['volume'] = 500
        self.assertIsNone(sv.evaluate(rows, HOUR+600))

    def test_worker_stop_argument_and_schedule(self):
        import threading
        from postgres_store import resilient_worker
        stop = threading.Event()
        store = Mock()
        with patch('strk_volume.time.time', return_value=HOUR+605), \
                patch.object(sv, 'scan', side_effect=lambda *_: stop.set()) as scan:
            resilient_worker(sv.worker, 'strk')(store, 'fake', True, None, stop)
        scan.assert_called_once_with(store, 'fake', True, HOUR+600, None)


class Delivery(PostgresTestCase):
    def setUp(self):
        self.store = TestStore()
        self.db = psycopg.connect(database_url(), autocommit=True,
                                  options='-c search_path=bot_runtime,pg_catalog')
        self.addCleanup(self.db.close)
        self.db.execute('INSERT INTO managed_config VALUES(1,1,1,%s)',
                        (json.dumps(dict(assets=[dict(enabled=True, provider='kraken',
                         symbol='PF_STRKUSD', timeframes=['1h'])])),))
        self.store.log = Mock()
        self.send = Mock(return_value=23)
        for item in [patch('telegram_delivery.source',return_value={}),
                     patch('local_settings.delivery_dry_run',side_effect=lambda _,fallback:fallback)]:
            item.start()
            self.addCleanup(item.stop)

    def invoke(self, minute=10, dry=False, delay=6):
        stamp = HOUR+minute*60
        with patch('strk_volume.time.time', return_value=stamp+delay), \
                patch.object(sv, 'history', return_value=candles(minute)):
            sv.scan(self.store, '1:fake', dry, stamp, self.send)

    def status(self):
        return self.db.execute('SELECT status FROM strk_volume_signals').fetchall()

    def test_one_delivery_for_two_checks(self):
        self.invoke()
        self.invoke()
        self.invoke(15)
        self.assertEqual(self.status(), [('sent',)])
        self.send.assert_called_once()
        self.assertEqual(self.send.call_args.args[1], '-5420465324')
        row = self.db.execute("SELECT details FROM activity_log WHERE event='telegram-delivered'").fetchone()
        self.assertEqual(json.loads(row[0])['event_id'], sv.event_id(HOUR))

    def test_ambiguous_send_has_no_fallback(self):
        self.send.side_effect = TimeoutError()
        with self.assertRaises(TimeoutError):
            self.invoke()
        self.invoke(15)
        self.send.assert_called_once()
        self.assertEqual(self.status(), [('sending',)])

    def test_recover_after_ack(self):
        with patch.object(sv, 'reconcile', side_effect=ConnectionError()):
            with self.assertRaises(ConnectionError):
                self.invoke()
        self.invoke()
        self.assertEqual(self.status(), [('sent',)])
        self.send.assert_called_once()

    def test_dry_or_stale(self):
        self.invoke(delay=60)
        self.assertFalse(self.status())
        self.invoke(dry=True)
        self.invoke(15)
        self.assertEqual(self.status(), [('dry-run',)])
        self.send.assert_not_called()

    def test_disabled(self):
        self.db.execute('UPDATE managed_config SET payload=%s', ('{"assets":[]}',))
        self.invoke()
        self.assertFalse(self.status())
        self.send.assert_not_called()

    def test_runtime_gate(self):
        from postgres_store import WorkerOwned
        self.db.execute('UPDATE runtime_control SET effects_enabled=false')
        with self.assertRaises(WorkerOwned):
            self.invoke()
        self.send.assert_not_called()

    def test_later_checkpoint_if_first_does_not_qualify(self):
        with patch.object(sv, 'evaluate', return_value=None):
            self.invoke()
        self.invoke(15)
        self.assertEqual(self.status(), [('sent',)])
        self.assertIn('1h +15m', self.send.call_args.args[2])
