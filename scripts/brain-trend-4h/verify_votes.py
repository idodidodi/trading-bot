"""Offline scoring checks, plus scanner-to-Brain replay in disposable PostgreSQL."""
import itertools
from contextlib import nullcontext
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace as Obj
import unittest
from unittest.mock import patch

import psycopg
from brain import numeric
from signal_contract import signal_event
from signal_service import publish
import trend_pin_bars as pins
from trend_votes import FRAME, snapshot


def example(sign=1):
    bars = []
    for i in range(31):
        close = 100 + sign * i
        bars.append(Obj(start=i*FRAME, end=(i+1)*FRAME, open=close,
                        high=close+.2, low=close-.2, close=close))
    # A small counter-move followed by a trend pin.
    for i, price, wick in ((31, 29.5, .2), (32, 29.3, 1)):
        close = 100 + sign * price
        bars.append(Obj(start=i*FRAME, end=(i+1)*FRAME, open=close-sign*.1,
                        high=close+(.1 if sign > 0 else wick),
                        low=close-(wick if sign > 0 else .1), close=close))
    sig = pins.detect(bars, pins.load_rules(), 'kraken:Kraken:PF_TIAUSD', 'PF_TIAUSD', '4h')[-1]
    assert sig['confirmed_at'] == bars[-1].end
    return bars, sig


def event(bars, signal):
    return signal_event(pins.STRATEGY, signal) | dict(trend_votes=snapshot(bars, signal))


def adjusted(e, before=5):
    audit = {}
    value, _ = numeric.trend_adjustment(e, before, 'baseline', audit)
    return value


class Votes(unittest.TestCase):
    def test_both_sides_and_all_vote_combinations(self):
        for side in (1, -1):
            e = event(*example(side))
            self.assertEqual(adjusted(e), 6)
            self.assertEqual(adjusted(e, 10), 10)
            flip = 'bearish' if side > 0 else 'bullish'
            opposite = e | dict(direction=flip, evidence=e['evidence'] | dict(direction=flip))
            self.assertEqual(adjusted(opposite), 3)
            self.assertEqual(adjusted(opposite, 2), 2)
            for a, b, c in itertools.product((-1, 0, 1), repeat=3):
                votes = e['trend_votes'] | dict(sma8=10+a, sma21=10, rsi14=50+b,
                                                 plus_di14=20+c, minus_di14=20)
                expected = 6 if a == b == c == side else 3 if a == b == c == -side else 5
                self.assertEqual(adjusted(e | dict(trend_votes=votes)), expected)

    def test_closed_history(self):
        bars, sig = example()
        v = snapshot(bars, sig)
        self.assertEqual(v['history'], len(bars))
        self.assertEqual(snapshot(bars+[Obj(end=bars[-1].end+FRAME)], sig), v)
        self.assertIsNone(snapshot(bars[-20:], sig))
        self.assertIsNone(snapshot(bars[:-1], sig))
        self.assertIsNone(snapshot(bars[:-2]+bars[-1:], sig))
        self.assertIsNone(snapshot(bars, sig | dict(close=1)))
        bars[20].high = float('nan')
        self.assertIsNone(snapshot(bars, sig))

    def test_missing_stale_invalid_and_scope(self):
        bars, sig = example()
        e = event(bars, sig)
        for delta in [dict(strategy='pin-bars'), dict(strategy_version='trend-pin-bars-v3'),
                      dict(timeframe='1h'), dict(instrument=dict(source='csv:Kraken:PF_TIAUSD')),
                      dict(evidence={}), dict(instrument=dict(source=None)),
                      dict(instrument=dict(source='kraken:Kraken:')),
                      dict(evidence=e['evidence'] | dict(direction='bearish')),
                      dict(occurred_at=e['occurred_at']+FRAME),
                      dict(trend_votes=None), dict(trend_votes={})]:
            self.assertEqual(adjusted(e | delta), 5)
        for key, value in [('as_of', 1), ('history', 20), ('method', 'old'), ('sma8', 0),
                           ('sma21', True), ('rsi14', 101), ('minus_di14', float('nan')),
                           ('plus_di14', float('inf')), ('sma8', 'high'), ('sma8', 10**340)]:
            self.assertEqual(adjusted(e | dict(trend_votes=e['trend_votes'] | {key:value})), 5)
        for change in [dict(source='csv:Kraken:PF_TIAUSD'), dict(timeframe='1h'),
                       dict(version='trend-pin-bars-v3'), dict(setup='reversal')]:
            self.assertIsNone(snapshot(bars, sig | change))

    def test_signal_to_decision(self):
        # Only the new temporary Unix socket can be used. The tests have no network listener.
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            data = str(Path(tmp)/'pg')
            subprocess.run(['initdb', '-D', data, '-U', 'tester', '-A', 'trust', '--no-locale',
                            '-E', 'UTF8'], check=True, stdout=subprocess.DEVNULL)
            ctl = ['pg_ctl', '-D', data, '-w']
            subprocess.run(ctl+['-l', tmp+'/log', '-o', f"-k {tmp} -p 54918 -c listen_addresses=''",
                                'start'], check=True)
            try:
                with psycopg.connect(host=tmp, port=54918, user='tester', dbname='postgres',
                                     autocommit=True) as db:
                    self.exercise(db)
            finally:
                subprocess.run(ctl+['-m','fast','stop'], check=True)

    def exercise(self, db):
        db.execute("""
            CREATE SCHEMA bot_runtime;
            CREATE SCHEMA brain_numeric;
            SET search_path=bot_runtime;
            CREATE TABLE signal_stream_clock(id int PRIMARY KEY,value bigint);
            INSERT INTO signal_stream_clock VALUES (1,0);
            CREATE TABLE signal_events(cursor bigint PRIMARY KEY,event_id text UNIQUE,
                signal_id text,published_at bigint,payload jsonb);
            CREATE TABLE trend_pin_bar_state(feed text,timeframe text,last_end bigint,PRIMARY KEY(feed,timeframe));
            CREATE TABLE trend_pin_bar_signals(id text PRIMARY KEY,confirmed_at bigint,payload jsonb);
            CREATE TABLE brain_numeric.checkpoint(singleton boolean PRIMARY KEY,floor_cursor bigint,last_cursor bigint);
            CREATE TABLE brain_numeric.invalidations(signal_id text PRIMARY KEY,event_cursor bigint);
            CREATE TABLE brain_numeric.decisions(signal_id text PRIMARY KEY,event_cursor bigint UNIQUE,
                feed text,direction text,strategy text,timeframe text,occurred_at bigint,score int,
                parent_id text,stage_status text,wyckoff jsonb,reason text,policy jsonb);
        """)
        self.assertEqual(numeric.batch(db), 0)
        bars, sig = example()
        sid = signal_event(pins.STRATEGY, sig)['signal_id']
        asset = dict(id='PF_TIAUSD', symbol='PF_TIAUSD', provider='kraken', exchange='Kraken')
        feed = f"{asset['id']}@{sig['source']}@{sig['version']}"
        db.execute("INSERT INTO trend_pin_bar_state VALUES(%s,'4h',%s)", (feed, sig['candle_at']))
        store = Obj(connect=lambda: nullcontext(Obj(execute=db.execute, require_table=lambda name: None)))
        modules = dict(scanner_control=Obj(initialize=lambda db: None),
                       signal_volume=Obj(save=lambda *a, **k: None, snapshot=lambda *a: {}),
                       companion_scans=Obj(log_only=lambda asset: True),
                       postgres_store=Obj(RETRYABLE=(), DatabaseError=Exception),
                       velotrade_watchlist=Obj(evidence=lambda asset: {}),
                       near_alerts=Obj(annotation=lambda *a, **k: {}),
                       pinbar_chart=Obj(snapshot=lambda *a: []))
        with patch.dict(sys.modules, modules):
            result = pins.scan(store, asset, '4h', bars, pins.load_rules(), bars[-1].end)
            self.assertEqual(result['new_signals'], 1)
        saved = db.execute('SELECT payload FROM trend_pin_bar_signals').fetchone()[0]
        observed = db.execute('SELECT payload FROM signal_events').fetchone()[0]
        from trend_votes import public_fields
        self.assertEqual(public_fields(saved['trend_votes'] | dict(private_field='omit')), saved['trend_votes'])
        self.assertEqual(observed['signal_id'], sid)
        self.assertEqual(observed['trend_votes'], saved['trend_votes'])
        # A publication retry with different context keeps the original event and decision.
        changed = saved | dict(market='unknown', trend_votes=saved['trend_votes'] | dict(rsi14=0))
        publish(db, pins.STRATEGY, changed)
        self.assertEqual(numeric.batch(db), 1)
        self.assertEqual(numeric.batch(db), 0)
        self.assertEqual(db.execute('SELECT score,policy FROM brain_numeric.decisions').fetchone(),
                         (6, dict(vars(numeric.CANDIDATE_POLICY), before=5, trend_votes=saved['trend_votes'],
                                  version=numeric.TREND_RULE_VERSION)))
        publish(db, pins.STRATEGY, saved | dict(direction='bearish'))
        publish(db, pins.STRATEGY, changed, kind='updated')
        publish(db, pins.STRATEGY, changed | dict(source='kraken:Kraken:PF_OTHER'), origin='replay')
        publish(db, pins.STRATEGY, sig | dict(source='kraken:Kraken:PF_OTHER'))
        self.assertEqual(numeric.batch(db), 4)
        self.assertEqual(db.execute('SELECT score FROM brain_numeric.decisions ORDER BY event_cursor').fetchall(),
                         [(6,), (3,), (5,)])


if __name__ == '__main__':
    unittest.main()
