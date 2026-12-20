from datetime import datetime, timezone
import json
import os
from unittest.mock import patch, MagicMock
import unittest

import daily_market_report as daily
from test_postgres_support import PostgresTestCase, TestStore

def midnight(day):
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())

CONFIG = dict(stock_reports={'enabled':True}, assets=[
    dict(id='EURUSD',market='forex',provider='colmex',exchange='Colmex-MT4'),
    dict(id='DOGEUSD',market='crypto',provider='twelvedata',symbol='DOGE/USD',
         timeframe_providers={'daily':'kraken'}),
    dict(id='BTC',provider='kraken',market='crypto',enabled=False),
    dict(id='AAPL',market='stock',provider='alpaca')
])

class MarketTests(unittest.TestCase):
    def test_utc_calendar(self):
        for day in ('2026-12-19','2026-12-20','2026-12-25','2027-01-01','2026-07-05'):
            self.assertEqual([target[:3] for target in daily.targets(CONFIG,midnight(day))],
                             [('crypto','DOGEUSD','kraken:Kraken:DOGE/USD')])
        for day in ('2026-12-21','2026-07-06','2026-07-10'):
            self.assertEqual(len(list(daily.targets(CONFIG,midnight(day)))),2)

    def test_weekday_and_partial_coverage(self):
        t = midnight('2026-12-21')
        end = t * 1000
        config = dict(CONFIG, assets=CONFIG['assets'] + [
            dict(id='USDJPY', market='forex', provider='colmex')])
        db = MagicMock()
        bars = [(end-(i+1)*86400000,end-i*86400000,10,11,9,10) for i in range(300)]
        db.execute.return_value.fetchall.side_effect = [[], bars, []]
        body = daily.summary(db, config, t)
        self.assertIn('Forex</b> · 1 checked', body)
        self.assertIn('unavailable — USDJPY', body)
        self.assertIn('unavailable — DOGEUSD', body)
        self.assertEqual(body.count('Bullish (0)'), 3)

    def test_only_fresh_closed_matches(self):
        db=MagicMock()
        t=midnight('2026-12-21')
        end=t*1000
        rows=[(end-(i+1)*86400000,end-i*86400000,10,11,9,10) for i in range(300)]
        db.execute.return_value.fetchall.side_effect=[rows,rows[1:]]
        match=dict(confirmed_at=end,direction='bullish')
        with patch('scanner.detect',return_value=[match,match]) as rsi, \
             patch('rsi_pb.detect',return_value=[match,match]) as combined, \
             patch('pin_bars.detect',return_value=[dict(match,direction='bearish'),dict(match,confirmed_at=end-1)]):
            body=daily.summary(db,CONFIG,t)
        self.assertTrue(rsi.call_args.kwargs['provisional'])
        self.assertIn('Bullish (1)  DOGEUSD',body)
        self.assertIn('Bearish (1)  DOGEUSD',body)
        self.assertIn('RSI + PB\n🟢 Bullish (1)  DOGEUSD',body)
        self.assertEqual(combined.call_args.args[-1]['provider'],'kraken')
        self.assertEqual(body.count('DOGEUSD'),3)
        self.assertNotIn('Forex',body)
        self.assertNotIn('EURUSD',body)


class DeliveryTests(PostgresTestCase):
    def test_once_across_restarts_with_real_ledger(self):
        store=TestStore()
        t=midnight('2026-12-20')
        with store.connect() as db:
            db.execute("INSERT INTO managed_config VALUES(1,1,1,%s)",(json.dumps(CONFIG),))
            db.execute("""INSERT INTO candle_cache
                SELECT 'kraken:Kraken:DOGE/USD','DOGEUSD','daily',
                (%s::bigint-(i+1)*86400000::bigint),(%s::bigint-i*86400000::bigint),10,11,9,10
                FROM generate_series(0,299) i""",(t*1000,t*1000))
        with patch.dict(os.environ,PERIODIC_DIGEST_ENABLED='true',TELEGRAM_STOCK_REPORT_CHAT_ID='-123',
                        TELEGRAM_BOT_TOKEN='123:fake'), \
             patch('report_digest.delivery_dry_run',return_value=True) as dry, \
             patch('report_channels.urllib.request.urlopen') as send:
            send.return_value.__enter__.return_value.read.return_value=b'{"result":{"message_id":42}}'
            daily.DailyReport().poll(store,t+600)
            dry.return_value=False
            report=daily.DailyReport()
            report.poll(store,t+599)
            report.poll(store,t+3600)
            send.assert_not_called()
            report.poll(store,t+600)
            daily.DailyReport().poll(store,t+720)
            send.assert_called_once()
            payload=json.loads(send.call_args.args[0].data)
            self.assertEqual(payload['chat_id'],'-123')
            self.assertIn('Crypto',payload['text'])
            self.assertNotIn('Forex',payload['text'])
            self.assertNotIn('unavailable',payload['text'])
