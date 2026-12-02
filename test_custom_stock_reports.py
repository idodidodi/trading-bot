import json
import tempfile
import unittest
from pathlib import Path
from io import BytesIO
from unittest.mock import patch
from pypdf import PdfReader
import custom_stock_reports as custom
import stock_reports as reports
from platform_app import load_rules
from test_stock_report_schedule import ny
from test_stock_reports import fixture
from test_postgres_support import PostgresTestCase, TestStore


class CustomUniverseTests(unittest.TestCase):
    def test_merged_list_is_unique_and_contains_only_selected_us_stocks(self):
        members=custom.membership()['members']
        self.assertEqual(len(members),259)
        for ticker in ('TSEM','TEVA','TSLA','HOOD','WGS','EROC','AAPL',
                       'ACHR','ANT','ARKK','BITX','P','NSLR','SPY','NASA'):
            self.assertIn(ticker,members)
        for ticker in ('4704.T','053800.KQ','HO.PA','TASE:TSEM','EURUSD','BTCUSD','TA35',
                       'OST','PSTG','SSSS'):
            self.assertNotIn(ticker,members)

    def test_invalid_or_duplicate_list_fails_closed(self):
        for content in ('Ticker,Company_Name,Subsector\nAAPL,Apple,Tech\nAAPL,Apple,Tech\n',
                        'Ticker,Company_Name,Subsector\nNASDAQ:AAPL,Apple,Tech\n',
                        'Ticker,Company_Name,Subsector\n', 'Ticker,ETF\nAAPL,XLK\n'):
            with self.subTest(content=content),tempfile.TemporaryDirectory() as folder:
                path=Path(folder)/'stocks.txt';path.write_text(content)
                with self.assertRaises(ValueError):custom.membership(path)

    def test_reuses_existing_schedules_and_only_requested_strategies(self):
        for instant in ('2026-11-30T16:20:00','2026-11-29T01:00:00',
                        '2026-12-01T01:00:00','2026-11-27T11:00:00','2026-11-30T14:00:00'):
            now=ny(instant);old=reports.schedules(now)
            for key,job in custom.jobs(now):
                original=old[key.removeprefix('custom-stocks:')]
                expected=[s for s in original['strategies'] if s in ('rsi','pin-bars')]
                if key == 'custom-stocks:monthly': expected.append('pin-bars')
                self.assertEqual(job['strategies'],expected)
                for field in ('scheduled_at','expires_at','frame','mode'):
                    self.assertEqual(job[field],original[field])
            self.assertEqual(reports.schedules(now),old)
        self.assertEqual(list(custom.jobs(ny('2026-11-26T16:20:00'))),[])

    def test_custom_pdf_titles_and_filenames_do_not_change_sp500(self):
        run=fixture();run['strategies']=['rsi','pin-bars']
        run['rows']=[dict(ticker='AAPL',name='Apple',sector='Hardware',strategy=s,direction=d,
            start=run['period']['start'],end=run['cutoff'],open=100,close=110)
            for s in run['strategies'] for d in reports.DIRECTIONS]
        regular=reports.artifacts(run)
        added=reports.artifacts(dict(run,report_group={'id':'custom-stocks','label':'Custom Stocks'}))
        self.assertEqual(len(regular),4);self.assertEqual(len(added),4)
        for doc in regular:
            self.assertTrue(doc['filename'].startswith('sp500-'))
            self.assertIn('S&P 500',doc['caption'])
        for doc in added:
            self.assertTrue(doc['filename'].startswith('custom-stocks-'))
            text=PdfReader(BytesIO(doc['content'])).pages[0].extract_text()
            self.assertIn('Custom Stocks',text);self.assertIn('Subsector',text)
            self.assertNotIn('S&P 500',text)


class CustomPersistenceTests(PostgresTestCase):
    def setUp(self):
        self.store=TestStore();self.now=ny('2026-11-30T16:20:00')

    def execute(self, enabled=True, send_error=None):
        sample=fixture()['membership']
        def evaluate(ticker,bars,run):
            return ([dict(ticker=ticker,name='Apple',sector='Hardware',strategy=s,direction='bullish',
                    start=run['period']['start'],end=run['cutoff'],open=100,close=110)
                    for s in run['strategies']],
                    [dict(ticker=ticker,strategy=s,reason='',candles=250) for s in run['strategies']])
        with patch('stock_reports.time.time',return_value=self.now/1000), \
             patch('stock_report_data.membership',return_value=sample), \
             patch('custom_stock_reports.membership',return_value=sample), \
             patch('stock_report_data.fetch_batch',return_value={}), \
             patch('stock_report_data.market_caps',return_value={'values':{}}), \
             patch('stock_reports.evaluate',side_effect=evaluate), \
             patch('local_settings.delivery_dry_run',return_value=False), \
             patch('telegram_documents.deliver_document',side_effect=send_error) as send:
            reports.run_due(self.store,{'stock_reports':{'enabled':True,'custom_stocks':enabled}},load_rules(),self.now)
        return send

    def test_addition_preserves_existing_documents_and_allows_same_stock(self):
        self.execute(False)
        with self.store.connect() as db:
            before=db.execute('SELECT id,content,delivered FROM stock_report_documents ORDER BY id').fetchall()
        send=self.execute(True)
        self.assertEqual(send.call_count,6)
        self.assertTrue(all(c.args[1].startswith('custom-stocks:daily:') for c in send.call_args_list))
        with self.store.connect() as db:
            after=db.execute("SELECT id,content,delivered FROM stock_report_documents WHERE run_id NOT LIKE 'custom-stocks:%' ORDER BY id").fetchall()
            self.assertEqual(before,after)
            self.assertEqual(db.execute('SELECT count(*) FROM stock_report_runs').fetchone()[0],2)
        self.assertFalse(self.execute(True).called)

    def test_custom_retry_does_not_resend_existing_report(self):
        self.execute(False)
        self.execute(True,RuntimeError('delivery unavailable'))
        with self.store.connect() as db:
            before=db.execute("SELECT id,content FROM stock_report_documents WHERE run_id LIKE 'custom-stocks:%' ORDER BY id").fetchall()
            db.execute("UPDATE stock_report_runs SET next_attempt=0 WHERE id LIKE 'custom-stocks:%'")
        send=self.execute(True)
        self.assertTrue(all(c.args[1].startswith('custom-stocks:daily:') for c in send.call_args_list))
        with self.store.connect() as db:
            self.assertEqual(before,db.execute("SELECT id,content FROM stock_report_documents WHERE run_id LIKE 'custom-stocks:%' ORDER BY id").fetchall())

    def test_old_universe_fallback_never_uses_custom_membership(self):
        sample=fixture()['membership'];sample['members']={'CUSTOM':{'name':'Custom','sector':'Test'}}
        with self.store.connect() as db:
            db.execute("INSERT INTO stock_report_runs(id,day,frame,state,payload) VALUES('custom','2026-11-29','daily','sent',%s)",
                       (json.dumps({'membership':sample,'report_group':{'id':'custom-stocks'}}),))
        with patch('stock_report_data.membership',return_value=fixture()['membership']) as membership, \
             patch('stock_report_data.fetch_batch',return_value={}), \
             patch('stock_report_data.market_caps',return_value={'values':{}}), \
             patch('stock_reports.time.time',return_value=self.now/1000), \
             patch('local_settings.delivery_dry_run',return_value=True):
            reports.process(self.store,'daily',load_rules(),self.now,None)
        membership.assert_called_once_with(None)
