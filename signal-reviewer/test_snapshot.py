"""Integration check against an empty disposable PostgreSQL database."""
import json
import os
import time
import unittest

import psycopg
from snapshot import snapshot, digest, divergence_event


@unittest.skipUnless(os.getenv("DISPOSABLE_REVIEW_DSN"), "needs empty disposable database")
class SnapshotTest(unittest.TestCase):
    def test_export(self):
        with psycopg.connect(os.environ["DISPOSABLE_REVIEW_DSN"]) as db:
            db.execute("""
                CREATE SCHEMA bot_runtime;
                SET search_path TO bot_runtime;
                CREATE FUNCTION bot_runtime.read_routes() RETURNS jsonb LANGUAGE SQL AS $$
                    SELECT '{"routes":{"stocks.rsi":"-12345","stocks.pin-bars":"-67890"}}'::jsonb
                $$;
                CREATE TABLE telegram_event_routes(event text, chat text);
                CREATE TABLE telegram_delivery(id text, accepted bigint, outcome text);
                CREATE TABLE signals(payload text, status text, received float);
                CREATE TABLE notification_queue(id text, status text);
                CREATE TABLE pin_bar_signals(id text, payload text, confirmed_at bigint);
                CREATE TABLE candle_cache(feed text,timeframe text,start bigint,"end" bigint,
                    open float,high float,low float,close float);
            """)
            at = int(time.time() * 1000) - 3600000
            signal = dict(symbol="TEST", timeframe="5m", confirmed_at=at,
                          direction="bullish", pivot2=at-600000)
            for _ in range(2):
                db.execute("INSERT INTO signals VALUES(%s,'sent',%s)", (json.dumps(signal), time.time()))
            for key in ["yes", "no"]:
                db.execute("INSERT INTO notification_queue VALUES(%s,'sent')", ("pin-bars:" + key,))
                db.execute("INSERT INTO pin_bar_signals VALUES(%s,%s,%s)", (key, json.dumps(signal), at))
            for event, chat, accepted in [(divergence_event(signal), "-12345", 1),
                                          ("notification:pin-bars:yes", "-67890", 1),
                                          ("notification:pin-bars:no", "-67890", 0)]:
                db.execute("INSERT INTO telegram_event_routes VALUES(%s,%s)", (event, chat))
                key = digest("123\0" + chat) + ":" + digest(event)
                db.execute("INSERT INTO telegram_delivery VALUES(%s,%s,'sent')", (key, accepted))
            for i, prices in enumerate([(100, 100, 100, 100), (100, 101.2, 99.9, 101)]):
                db.execute("INSERT INTO candle_cache VALUES('TEST','5m',%s,%s,%s,%s,%s,%s)",
                           (at+(i-1)*300000, at+i*300000, *prices))
            for feed in ["TEST", "OTHER"]:
                db.execute("INSERT INTO candle_cache VALUES(%s,'1m',%s,%s,100,100,99,99)",
                           (feed, at, at+60000))
            db.commit()
            data = snapshot(db, "123", 7)
            self.assertEqual(db.execute("SHOW transaction_read_only").fetchone()[0], "on")
            self.assertEqual([len(g["signals"]) for g in data["groups"]], [1, 1])
            self.assertEqual(len(next(iter(data["candles"].values()))), 2)
            feed = data["groups"][0]["signals"][0]["feedKey"]
            self.assertEqual(list(data["lower"]), [feed])
            self.assertEqual(data["lower"][feed]["1m"], [(at, at+60000, 100, 100, 99, 99)])
            self.assertNotIn("-12345", json.dumps(data))
            db.rollback()
            self.assertFalse(any(g["signals"] for g in snapshot(db, "456", 7)["groups"]))


if __name__ == "__main__":
    unittest.main()
