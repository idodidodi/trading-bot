"""Integration test with a fresh private PostgreSQL cluster and real publisher."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import psycopg

from brain.worker import drain, momentum
from signal_service import publish


class ShadowTest(unittest.TestCase):
    def test_momentum(self):
        def classify(prices):
            return momentum([(x + 1, x - 1, x) for x in prices])

        self.assertEqual(classify(range(20)), 'bullish')
        self.assertEqual(classify(range(20, 0, -1)), 'bearish')
        self.assertEqual(classify(range(19)), 'unknown')
        self.assertEqual(classify([0] * 10 + [100] * 10), 'neutral')
        self.assertEqual(classify([x / 10 for x in range(20)]), 'neutral')
        self.assertEqual(classify([0, 20] * 10), 'neutral')
        self.assertEqual(classify([*range(19), float('nan')]), 'unknown')

    def test_shadow(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as root:
            data = root + '/db'
            subprocess.run(['initdb', '-D', data, '-A', 'trust', '--no-locale',
                            '-E', 'UTF8'], check=True, stdout=subprocess.DEVNULL)
            subprocess.run(['pg_ctl', '-D', data, '-l', root + '/log', '-o',
                            f"-k {root} -c listen_addresses=''", '-w', 'start'], check=True)
            try:
                dsn = f'host={root} dbname=postgres'
                with psycopg.connect(dsn, autocommit=True) as db:
                    db.execute('CREATE SCHEMA bot_runtime; SET search_path TO bot_runtime,public')
                    for role in ('anon', 'authenticated', 'trading_worker'):
                        db.execute('CREATE ROLE ' + role)
                    db.execute(Path('cloud/signal-service.sql').read_text())
                    db.execute(Path('brain/install.sql').read_text())
                    db.execute(Path('brain/install.sql').read_text())
                    db.execute("""CREATE TABLE candle_cache(feed text, timeframe text,
                        start bigint, "end" bigint, high float, low float, close float)""")
                    from brain.test_feedback import check_feedback, check_summary
                    check_summary(self)
                    check_feedback(self, db)
                    self.check_momentum(db)
                    self.check_events(db, dsn)
            finally:
                subprocess.run(['pg_ctl', '-D', data, '-m', 'fast', '-w', 'stop'], check=True)

    def check_momentum(self, db):
        with db.transaction(force_rollback=True):
            db.execute("""INSERT INTO candle_cache
                SELECT feed, tf, i*3600000, (i+1)*3600000, price+1, price-1, price
                FROM generate_series(1,22) i,
                (VALUES ('a','1h'),('b','1h'),('a','5m')) f(feed,tf),
                LATERAL (SELECT CASE WHEN i>20 THEN 500
                    WHEN feed='a' AND tf='1h' THEN 100-i ELSE i END price) p""")
            pin = dict(source='a', symbol='X', version='v1', timeframe='1h',
                       direction='bullish', candle_at=21*3600000, confirmed_at=22*3600000)
            publish(db, 'pin-bars', pin)
            publish(db, 'pin-bars', pin | dict(direction='bearish'))
            publish(db, 'pin-bars', pin | dict(source='b', direction='bearish'))
            publish(db, 'pin-bars', pin | dict(source='missing'))
            drain(db)

            def scores():
                return db.execute("""SELECT stars, prior_momentum FROM brain.ratings
                    WHERE strategy='pin-bars' ORDER BY source, direction""").fetchall()

            self.assertEqual(scores(), [(2, 'bearish'), (1, 'bearish'),
                                        (1, 'bullish'), (2, 'unknown')])
            db.execute('DELETE FROM candle_cache')
            publish(db, 'pin-bars', pin, kind='updated')
            parent = pin | dict(confirmed_at=21*3600000)
            publish(db, 'rsi', parent)
            drain(db)
            self.assertEqual(scores()[1], (3, 'bearish'))
            self.assertEqual(db.execute("SELECT stars FROM brain.ratings WHERE strategy='rsi'").fetchone(), (2,))
            publish(db, 'rsi', parent, kind='invalidated')
            drain(db)
            self.assertEqual(scores()[1], (1, 'bearish'))

    def check_events(self, db, dsn):
        def send(strategy, at, direction='bullish', source='kraken:XRP', **options):
            publish(db, strategy, dict(source=source, symbol='XRP', version='v1',
                    timeframe='15m' if strategy == 'rsi' else '1h',
                    direction=direction, confirmed_at=at), **options)

        def ratings():
            return db.execute("""SELECT occurred_at, stars, reason FROM brain.ratings
                WHERE source='kraken:XRP' AND direction='bullish' ORDER BY occurred_at""").fetchall()

        def batch(*args, **kwargs):
            with db.transaction():
                send(*args, **kwargs)

        with db.transaction():
            send('rsi', 3600000)
            send('rsi', 3600000)
            send('pin-bars', 3600000)
            send('pin-bars', 4500000, origin='replay')
            send('pin-bars', 4500000, direction='bearish')
            send('pin-bars', 4500000, source='other:XRP')
            send('momentum', 4500000)
            send('rsi', 7200001)
        drain(db, page_size=2)
        self.assertEqual(db.execute('SELECT last_cursor FROM brain.checkpoint').fetchone(), (7,))
        self.assertEqual([r[1] for r in ratings()], [2, 2, 2])
        batch('pin-bars', 7200000)
        drain(db)
        self.assertEqual(ratings()[-2:], [(7200000, 4, 'rsi -> pin-bars'),
                                           (7200001, 4, 'pin-bars -> rsi')])
        batch('pin-bars', 7200000, kind='invalidated')
        drain(db)
        self.assertEqual(ratings()[-1], (7200001, 2, 'rsi'))

        # Start the actual listener with a backlog. Then verify a new commit
        # wakes the worker and the output arrives after its checkpoint commits.
        batch('pin-bars', 10800000)
        db.execute('LISTEN brain_shadow_ready')
        worker = subprocess.Popen([sys.executable, 'brain/worker.py'],
                                  env=dict(os.environ, BRAIN_DATABASE_URL=dsn))
        try:
            notifications = db.notifies(timeout=5, stop_after=1)
            self.assertTrue(list(notifications))
            self.assertEqual(ratings()[-1][1], 4)
            with db.transaction(force_rollback=True):
                send('rsi', 11700000)
            self.assertFalse(list(db.notifies(timeout=.15, stop_after=1)))
            batch('rsi', 7200001, kind='invalidated')
            self.assertTrue(list(db.notifies(timeout=5, stop_after=1)))
            self.assertEqual(ratings()[-1], (10800000, 2, 'pin-bars'))
        finally:
            worker.terminate()
            worker.wait(timeout=5)

        # A missing cursor must roll back the entire page.
        batch('rsi', 11700000)
        batch('rsi', 12600000)
        batch('rsi', 13500000)
        db.execute('DELETE FROM signal_events WHERE cursor=13')
        with self.assertRaisesRegex(ValueError, 'Missing signal cursor 13'):
            drain(db)
        self.assertEqual(db.execute('SELECT last_cursor FROM brain.checkpoint').fetchone(), (11,))
        self.assertEqual(ratings()[-1], (10800000, 2, 'pin-bars'))
