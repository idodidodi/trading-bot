"""Disposable outbox -> service process -> operator readout. No external endpoints."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

import psycopg

from brain.numeric import CANDIDATE_POLICY, Policy, batch, rate, apply_stage, RULE_VERSION
from signal_service import publish


HOUR = 3600000
NEAR = 1797861600000  # 2026-12-21 16:00 Israel


class NumericTest(unittest.TestCase):
    def test_bounds(self):
        for strategy in ('trend-pin-bars','bb-pin-bars','rsi-pb','ma-cross','momentum','chase-4h-5m'):
            self.assertEqual(rate(strategy,'bullish','parent','Markdown',CANDIDATE_POLICY),(5,'baseline'))
        extreme = Policy(1, 8, 7, 9)
        self.assertEqual(rate('rsi', 'bullish', 'pin', None, extreme)[0], 10)
        self.assertEqual(rate('pin-bars', 'bearish', None, 'Markup', extreme)[0], 1)
        self.assertEqual(rate('pin-bars', 'bullish', 'rsi', 'Markdown', CANDIDATE_POLICY)[0], 4)
        with self.assertRaises(ValueError):
            Policy(opposing_stage=1)

    def test_stage_window(self):
        for before in range(1,11):
            for side in ('bullish','bearish'):
                for stage in ('Markup','Markdown','Unclear','Accumulation','Distribution',None,'Unknown'):
                    delta = 0
                    if 4 <= before <= 6 and stage in ('Markup','Markdown'):
                        delta = 1 if (stage=='Markup') == (side=='bullish') else -1
                    self.assertEqual(apply_stage(before,side,stage,CANDIDATE_POLICY)[0],before+delta)
                    self.assertEqual(rate('rsi',side,None,stage,CANDIDATE_POLICY)[0],5)
                    opposing=(side,stage) in (('bullish','Markdown'),('bearish','Markup'))
                    self.assertEqual(rate('pin-bars',side,'parent',stage,CANDIDATE_POLICY)[0],4 if opposing else 6)
                    self.assertEqual(rate('rsi',side,'parent',stage,CANDIDATE_POLICY)[0],6)

    def test_service(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as root:
            data = root + '/pg'
            subprocess.run(['initdb','-D',data,'-A','trust','--no-locale','-E','UTF8'],
                           check=True, stdout=subprocess.DEVNULL)
            subprocess.run(['pg_ctl','-D',data,'-l',root+'/log','-o',
                            f"-k {root} -c listen_addresses=''",'-w','start'], check=True)
            try:
                dsn = f'host={root} dbname=postgres'
                with psycopg.connect(dsn, autocommit=True) as db:
                    self.exercise(db, dsn)
            finally:
                subprocess.run(['pg_ctl','-D',data,'-m','fast','-w','stop'], check=True)

    def exercise(self, db, dsn):
        db.execute("""CREATE SCHEMA bot_runtime; SET search_path TO bot_runtime,public;
            CREATE ROLE anon; CREATE ROLE authenticated; CREATE ROLE trading_worker;
            CREATE ROLE brain_numeric_worker LOGIN;
            CREATE TABLE pin_bar_signals(id text PRIMARY KEY,confirmed_at bigint,payload text)""")
        db.execute(Path('cloud/signal-service.sql').read_text())
        db.execute(Path('brain/numeric.sql').read_text())
        db.execute("""ALTER TABLE brain_numeric.decisions DROP CONSTRAINT decisions_strategy_check,
                   ADD CONSTRAINT decisions_strategy_check CHECK(strategy IN ('rsi','pin-bars'))""")
        db.execute(Path('brain/expand-strategies.sql').read_text())
        db.execute(Path('brain/numeric-grants.sql').read_text())
        for role in ('trading_worker','authenticated','anon'):
            self.assertEqual(db.execute("""SELECT has_schema_privilege(%s,'brain_numeric','USAGE'),
                has_table_privilege(%s,'brain_numeric.decisions','SELECT')""", (role,role)).fetchone(),
                (False,False))
        self.assertFalse(db.execute("""SELECT EXISTS(SELECT 1 FROM pg_trigger t JOIN pg_class c
            ON c.oid=t.tgrelid WHERE c.relnamespace='brain_numeric'::regnamespace
            AND NOT t.tgisinternal)""").fetchone()[0])
        role_dsn = dsn+' user=brain_numeric_worker'
        env = dict(os.environ, BRAIN_NUMERIC_DATABASE_URL=role_dsn)
        command = [sys.executable, '-m', 'brain.numeric']

        def send(feed, at, side='bullish', stage=None, strategy='pin-bars', frame=None, **options):
            signal = dict(strategy=strategy, source=feed, symbol='NEARUSD', version='v1',
                          timeframe=frame or ('1h' if strategy=='pin-bars' else '15m'), direction=side,
                          confirmed_at=at, close=2.2408)
            with db.transaction():
                if strategy == 'pin-bars':
                    signal['candle_at'] = at-(4 if frame=='4h' else 1)*HOUR
                    if stage:
                        signal['wyckoff'] = dict(stage=stage, estimated=True, as_of=at,
                                                  version='wyckoff-estimate-v1')
                    identity = ['NEARUSD@'+feed+'@v1', signal['timeframe'], side, signal['candle_at']]
                    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
                    db.execute('INSERT INTO pin_bar_signals VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',
                               (key, at, json.dumps(signal)))
                publish(db, strategy, signal, **options)

        send('old', NEAR-HOUR)
        rejected = subprocess.run(command+['once'], env=dict(env, BRAIN_NUMERIC_DATABASE_URL=dsn),
                                  capture_output=True, text=True)
        self.assertIn('PermissionError', rejected.stderr)
        subprocess.run(command+['once'], env=env, check=True)
        send('kraken:configured:NEARUSD', NEAR, stage='Markdown')
        send('kraken:configured:NEARUSD', NEAR+HOUR, strategy='rsi')
        send('ignored', NEAR, origin='replay')
        send('baseline', NEAR, strategy='trend-pin-bars')
        worker = subprocess.Popen(command+['run'], env=env)
        try:
            for _ in range(100):
                if db.execute('SELECT last_cursor FROM brain_numeric.checkpoint').fetchone()==(5,):
                    break
                time.sleep(.05)
            self.assertIsNone(worker.poll())
            send('fresh', NEAR+HOUR*2, stage='Markup')
            for _ in range(160):
                if db.execute('SELECT last_cursor FROM brain_numeric.checkpoint').fetchone()==(6,):
                    break
                time.sleep(.05)
            cards = [json.loads(line) for line in subprocess.check_output(
                command+['recent'], env=env, text=True).splitlines()]
            self.assertEqual([(c['cursor'],c['score']) for c in cards], [(6,6),(5,5),(3,6),(2,4)])
            self.assertEqual(cards[3]['stage'], 'Markdown')
            self.assertIsNone(cards[3]['parent_id'])
            self.assertEqual(cards[3]['reason'], 'opposing Wyckoff stage')
            self.assertEqual(cards[2]['parent_id'], cards[3]['id'])
            self.assertEqual(cards[2]['reason'], 'pin-bars -> rsi')
            for card in cards:
                self.assertEqual(card['policy'], dict(window_ms=HOUR, pin_then_rsi=1,
                                                      rsi_then_pin=1, opposing_stage=1,
                                                      aligned_stage=1,version=RULE_VERSION))
            print('Standalone and confluence', cards[3], cards[2])
            print('New event while running', cards[0])
        finally:
            worker.terminate()
            worker.wait(timeout=5)

        subprocess.run(command+['once'], env=env, check=True)
        self.assertEqual(db.execute('SELECT count(*) FROM brain_numeric.decisions').fetchone(), (4,))
        with psycopg.connect(role_dsn, autocommit=True) as reader:
            for forbidden in ['DELETE FROM bot_runtime.signal_events',
                              'UPDATE brain_numeric.decisions SET score=1',
                              'SELECT * FROM bot_runtime.signal_subscriptions']:
                with self.assertRaises(psycopg.errors.InsufficientPrivilege):
                    reader.execute(forbidden)
            send('down', NEAR, stage='Markdown')
            send('up', NEAR, 'bearish', 'Markup')
            send('missing', NEAR)
            send('unclear', NEAR, stage='Unclear')
            send('down', NEAR+HOUR, strategy='rsi')
            send('pair', NEAR, strategy='rsi')
            send('pair', NEAR+1, stage='Markdown')
            send('other', NEAR+1, strategy='rsi')
            send('up', NEAR+1, strategy='rsi')
            send('down', NEAR+HOUR+1, strategy='rsi')
            send('equal', NEAR, strategy='rsi')
            send('equal', NEAR, stage='Markup')
            send('pair', NEAR, strategy='rsi', kind='invalidated')
            send('pair', NEAR+2, stage='Markdown')
            send('pair', NEAR+1, stage='Markdown', kind='updated')
            batch(reader)
            results = db.execute("""SELECT score,stage_status FROM brain_numeric.decisions
                WHERE event_cursor>6 ORDER BY event_cursor""").fetchall()
            self.assertEqual([r[0] for r in results], [4,4,5,5,6,5,4,5,5,5,5,6,4])
            self.assertEqual([results[2][1],results[3][1]], ['missing','saved'])
            self.assertEqual(batch(reader), 0)
            self.assertEqual(db.execute('SELECT count(*) FROM brain_numeric.decisions').fetchone(), (17,))
            # Dec 22, 22:00 Israel. Bullish 4h pin follows bullish 1h RSI by exactly an hour.
            at = 1797969600000
            for feed,side,stage in [('kraken:Kraken:PF_NEARUSD','bullish','Markdown'),
                                    ('mirror','bearish','Markup'),('aligned','bullish','Markup')]:
                send(feed, at-HOUR, side, strategy='rsi', frame='1h')
                send(feed, at, side, stage=stage, frame='4h')
            batch(reader)
            pairs = db.execute('''SELECT d.score,d.reason,d.wyckoff->>'stage',p.timeframe,d.timeframe,
                                   d.occurred_at-p.occurred_at,d.policy->>'version'
                FROM brain_numeric.decisions d JOIN brain_numeric.decisions p ON p.signal_id=d.parent_id
                WHERE d.event_cursor>21 ORDER BY d.event_cursor''').fetchall()
            self.assertEqual(pairs, [
                (4,'opposing Wyckoff stage','Markdown','1h','4h',HOUR,RULE_VERSION),
                (4,'opposing Wyckoff stage','Markup','1h','4h',HOUR,RULE_VERSION),
                (6,'rsi -> pin-bars','Markup','1h','4h',HOUR,RULE_VERSION)])
            send('gap', NEAR)
            db.execute('DELETE FROM signal_events WHERE cursor=28')
            with self.assertRaisesRegex(ValueError, 'Gap'):
                batch(reader)
            self.assertEqual(db.execute('SELECT last_cursor FROM brain_numeric.checkpoint').fetchone(), (27,))
