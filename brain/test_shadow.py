"""Integration test with a fresh private PostgreSQL cluster and real publisher."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

import psycopg

from brain.worker import drain
from signal_service import publish


class ShadowTest(unittest.TestCase):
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
                    self.check_events(db, dsn)
            finally:
                subprocess.run(['pg_ctl', '-D', data, '-m', 'fast', '-w', 'stop'], check=True)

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
