"""Volume-only changes must not alter price evidence, triggers or stored reviews."""
from dataclasses import asdict
import json
from pathlib import Path
import tempfile
import unittest

import signal_volume as volume
import volume_backfill as backfill
from test_postgres_support import TestStore, PostgresTestCase
from test_scanner import fixture
from scanner import detect
from platform_app import load_rules


def priced(bars, values):
    return [volume.bar(*asdict(b).values(), volume=values.get(i,10), source='kraken:spot',kind='base')
            for i,b in enumerate(bars)]


class Observations(unittest.TestCase):
    def test_prior_only_and_multiple_references(self):
        bars = priced(fixture(), {250:40, 256:20, 257:9000})
        s = dict(pivot2=bars[256].start, confirmed_at=bars[256].end,
                 divergences=[dict(pivot1=bars[i].start) for i in [250,251]])
        info = volume.snapshot(s,bars)
        self.assertEqual(info,volume.snapshot(s,bars[:257]))
        event = info['event']
        self.assertEqual(event['volume_avg_20'],11.5)
        self.assertEqual(event['rvol_20'],20/11.5)
        self.assertEqual(event['volume_percentile_100'],99)
        self.assertEqual(event['volume_change_pct'],100)
        self.assertEqual([r['p2_p1_ratio'] for r in info['references']], [.5,2])
        self.assertEqual(info['references'][0]['change_pct'],-50)
        s.update(confirmed_at=bars[257].end)
        self.assertEqual(volume.snapshot(s,bars)['event']['volume'],9000)
        self.assertEqual(volume.snapshot(s,bars)['pivot2']['volume'],20)

    def test_missing_partial_and_zero(self):
        bars = priced(fixture(), {0:None,1:-2,2:float('inf'),3:float('nan'),4:False,
                                 25:0,26:0,**dict.fromkeys(range(30,50),0)})
        for i in range(5):
            self.assertIsNone(volume.observation(bars,i)['volume'])
        self.assertIsNone(volume.observation(bars,24)['rvol_20'])
        self.assertEqual(volume.observation(bars,25)['rvol_20'],0)
        self.assertIsNone(volume.observation(bars,26)['volume_change_pct'])
        self.assertIsNone(volume.observation(bars,50)['rvol_20'])
        self.assertEqual(volume.observation(bars,70,partial=True)['volume_status'],'partial')
        self.assertIsNone(volume.observation(bars,70,partial=True)['rvol_20'])
        self.assertIsNone(volume.aggregate(bars[:10])['volume'])
        self.assertEqual(volume.aggregate(bars[5:10])['volume'],50)
        json.dumps([volume.observation(bars,i) for i in range(len(bars))],allow_nan=False)

    def test_gap_quarantines_indicators(self):
        bars = priced(fixture(),{})
        del bars[240]
        event = volume.observation(bars,len(bars)-1)
        self.assertEqual(event['volume'],10)
        self.assertIsNone(event['rvol_20'])
        self.assertIsNone(event['volume_percentile_100'])

    def test_price_contract_and_signal_parity(self):
        bars = fixture()
        with_volume = priced(bars,{})
        self.assertEqual([asdict(b) for b in bars],[asdict(b) for b in with_volume])
        self.assertEqual(vars(bars[0]),vars(with_volume[0]))
        self.assertEqual(bars, with_volume)
        self.assertEqual(with_volume, bars)
        self.assertEqual({bars[0], with_volume[0], priced(bars[:1], {0:30})[0]}, {bars[0]})
        self.assertNotEqual(bars[0], with_volume[1])
        for provisional in (False, True):
            args = load_rules(),'kraken:Kraken:NEAR/USD','4h'
            self.assertEqual(detect(bars,*args,provisional=provisional),
                             detect(with_volume,*args,provisional=provisional))

    def test_csv_identity_duplicate_revisions_and_gaps(self):
        feed='kraken:Kraken:NEAR/USD'
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/'source.csv'
            p.write_text('time,open,high,low,close,Volume\n1700000000,1,2,1,2,35\n1700000300,1,2,1,2,19\n')
            with self.assertRaises(ValueError):
                backfill.read_csv(p,feed,'5m','KRAKEN:NEARUSD.PM')
            rows,meta = backfill.read_csv(p,feed,'5m','KRAKEN:NEARUSD')
            self.assertEqual(len(meta['sha256']),64)
            self.assertEqual(len(rows),1)
            with self.assertRaises(ValueError):
                backfill.read_csv(p,feed,'15m','KRAKEN:NEARUSD')
            start=1700000000000
            prices=[(start,start+300000,1,2,1,2)]
            self.assertEqual(backfill.verified_bars(prices,feed,'5m',{},rows)[0].volume,35)
            self.assertIsNone(backfill.verified_bars(prices,feed,'5m',{start:34},rows)[0].volume)
            self.assertIsNone(backfill.verified_bars([(*prices[0][:-1],1)],feed,'5m',{},rows)[0].volume)
            p.write_text(p.read_text()+'1700000000,1,2,1,2,35\n')
            with self.assertRaises(ValueError):
                backfill.read_csv(p,feed,'5m','KRAKEN:NEARUSD')


class Persistence(PostgresTestCase):
    def test_live_evidence_and_idempotent_backfill(self):
        store = TestStore()
        feed = 'kraken:Kraken:NEAR/USD'
        bars = priced(fixture(), {256:50})
        matches = detect(bars,load_rules(),feed,'4h',provisional=True)
        s = next(s for s in matches if s['pivot2']==bars[256].start)
        info = volume.snapshot(s,bars)
        with store.connect() as db:
            db.execute("INSERT INTO signals(id,payload,received,status) VALUES('old',%s,1,'sent')", (json.dumps(s),))
            db.executemany('INSERT INTO candle_cache VALUES(%s,%s,%s,%s,%s,%s,%s,%s,%s)',
                           [(feed,'NEARUSD','4h',*asdict(b).values()) for b in bars])
            args=(db,feed,'4h',{b.start:b.volume for b in bars})
            self.assertEqual(backfill.reconstruct(*args)['eligible'],1)
            self.assertEqual(db.execute('SELECT count(*) FROM signal_volume').fetchone()[0],0)
            self.assertEqual(backfill.reconstruct(*args,apply=True)['eligible'],1)
            self.assertEqual(backfill.reconstruct(*args,apply=True),{})
            self.assertEqual(db.execute("SELECT payload FROM signals WHERE id='old'").fetchone()[0],json.dumps(s))
            self.assertEqual(db.execute("SELECT attributes->'event' FROM signal_volume WHERE signal_id='old'").fetchone()[0],info['event'])
        self.assertTrue(store.insert(s,volume_info=info))
        self.assertFalse(store.insert(s,volume_info=volume.snapshot(s,[])))
        with store.connect() as db:
            saved = db.execute("SELECT attributes FROM signal_volume WHERE origin='observed'").fetchall()
            self.assertEqual(saved,[(info,)])
            self.assertEqual(db.execute("SELECT volume,rvol_20 FROM signal_volume_parameters WHERE origin='observed'").fetchone(), (50,5))
            self.assertEqual(db.execute("SELECT count(*) FROM finding_keys").fetchone()[0],1)

    def test_pending_pinbar_freezes_original_pivot(self):
        import rsi_pb
        from test_rsi_pb import bars
        candles=priced(bars(),{256:13,257:28})
        store=TestStore()
        asset=dict(id='TEST',provider='csv',market='crypto')
        def scan(history):
            return rsi_pb.scan(store,asset,'4h',history,rsi_pb.load_rules(),history[-1].end)
        scan(candles[:257])
        scan(priced(bars(),{256:1000,257:28})[:258])
        with store.connect() as db:
            info=db.execute("SELECT attributes FROM signal_volume WHERE signal_table='rsi_pb_signals'").fetchone()[0]
            self.assertEqual(info['pivot2']['volume'],13)
            self.assertEqual(info['event']['volume'],28)
            self.assertNotIn('_volume_setup',db.execute('SELECT payload FROM rsi_pb_signals').fetchone()[0])
