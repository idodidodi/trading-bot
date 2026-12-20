import os
import unittest
from unittest.mock import patch
import report_digest as digest
import report_channels as channels
import test_custom_stock_reports as custom_tests
import stock_reports
from test_stock_report_schedule import ny
from test_postgres_support import PostgresTestCase, TestStore


class DigestTests(PostgresTestCase):
    execute = custom_tests.CustomPersistenceTests.execute

    def setUp(self):
        self.store=TestStore()
        self.now=ny('2026-11-30T16:20:00')
        self.start=self.now/1000
        self.enterContext(patch("report_digest.time.time",side_effect=lambda:self.now/1000))
        self.enterContext(patch.dict(os.environ, PERIODIC_DIGEST_ENABLED='true',REPORT_SIGNING_KEY='x'*32))
        self.enterContext(patch('report_digest.wake'))
        self.enterContext(patch('report_digest.delivery_dry_run',return_value=False))
        self.enterContext(patch('stock_report_watchlist.exchange_symbols',return_value={'AAPL':'NASDAQ:AAPL'}))
        self.upload=self.enterContext(patch('report_channels.publish'))
        self.telegram=self.enterContext(patch('report_channels.telegram'))
        self.email=self.enterContext(patch('report_channels.email',return_value=list(channels.RECIPIENTS)))

    def test_combined_retry_partial_mail_and_no_replay(self):
        self.assertFalse(self.execute().called)
        self.email.side_effect=[[channels.RECIPIENTS[0]],[channels.RECIPIENTS[1]]]
        digest.flush(self.store,self.start)
        self.assertEqual(self.telegram.call_count,1)
        body=self.telegram.call_args.args[-1]
        self.assertIn('S&amp;P 500',body)
        self.assertIn('Custom Stocks',body)
        self.assertIn('Bearish (0)',body)
        self.assertEqual(body.count('<a href='),5)
        self.assertEqual(self.upload.call_count,10)
        self.assertEqual(body.count('.html?'),5)
        self.assertIn('.html?',self.email.call_args.args[2])
        for call in self.upload.call_args_list:
            name,data,url=call.args
            if name.endswith('.html'):
                self.assertIn(b'Original PDF',data)
                self.assertIn((name[:-5]+'.pdf?').encode(),data)
        files=self.email.call_args.args[-2]
        self.assertEqual(len(files),5)
        self.assertTrue(all(n.endswith('.txt') and d==b'NASDAQ:AAPL\n' for n,d in files))
        digest.flush(self.store,self.start+301)
        self.assertEqual(self.email.call_args.args[-1],[channels.RECIPIENTS[1]])
        self.execute()
        digest.flush(self.store,self.start+602)
        self.assertEqual(self.email.call_count,2)
        self.assertEqual(self.telegram.call_count,1)
        self.assertEqual(self.upload.call_count,10)
        with self.store.connect() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM stock_report_runs WHERE state='sent'").fetchone()[0],2)

    def test_timeout_and_late_custom(self):
        with patch('custom_stock_reports.run_due'):
            self.execute()
        digest.flush(self.store,self.start+1700)
        self.telegram.assert_not_called()
        digest.flush(self.store,self.start+1800)
        self.assertIn('Partial batch',self.telegram.call_args.args[-1])
        self.execute()
        digest.flush(self.store,self.start+1801)
        self.assertEqual(self.telegram.call_count,2)
        self.assertNotIn('S&amp;P',self.telegram.call_args.args[-1])
        self.assertNotIn('Partial batch',self.telegram.call_args.args[-1])

    def test_upload_failure_then_telegram_failure(self):
        self.execute()
        self.upload.side_effect=OSError()
        digest.flush(self.store,self.start)
        self.email.assert_not_called()
        self.telegram.assert_not_called()
        self.upload.side_effect=None
        self.telegram.side_effect=OSError()
        digest.flush(self.store,self.start+301)
        self.email.assert_called_once()
        self.telegram.side_effect=None
        digest.flush(self.store,self.start+602)
        self.email.assert_called_once()
        self.assertEqual(self.telegram.call_count,2)

    def test_simultaneous_weekly_monthly(self):
        self.now=ny('2026-11-01T02:00:00')
        self.execute()
        digest.flush(self.store,self.now/1000)
        self.telegram.assert_called_once()
        body=self.telegram.call_args.args[-1]
        self.assertIn('Monthly',body)
        self.assertIn('Weekly',body)
        self.assertEqual(body.count('Custom Stocks'),2)
        self.assertEqual(len(self.email.call_args.args[-2]),9)
        for group in ('sp500', 'custom-stocks'):
            prefix = f'{group}-weekly-2026-11-01-pin-bars-bullish'
            self.assertIn(prefix + '.html?', body)
            self.assertIn(prefix + '.txt', dict(self.email.call_args.args[-2]))

    def test_preclose_both_frames(self):
        self.now=ny('2026-07-31T14:00:00')
        with patch('stock_report_data.fetch_preclose',return_value={}):
            self.execute()
        digest.flush(self.store,self.now/1000)
        self.telegram.assert_called_once()
        self.assertEqual(self.telegram.call_args.args[-1].count('Provisional'),4)

    def test_expired_provisional_is_not_announced(self):
        self.now=ny('2026-07-31T14:00:00')
        with patch('stock_report_data.fetch_preclose',return_value={}):
            self.execute()
        digest.flush(self.store,self.now/1000+7201)
        self.upload.assert_not_called()
        self.telegram.assert_not_called()
        self.email.assert_not_called()

    def test_no_matches_and_coverage_are_not_watchlists(self):
        self.execute()
        with self.store.connect() as db:
            db.execute("DELETE FROM stock_report_documents WHERE strategy IS NOT NULL")
            db.execute("UPDATE stock_report_runs SET payload=jsonb_set(payload::jsonb,'{rows}','[]')::text")
        digest.flush(self.store,self.start)
        self.assertIn('No matching watchlists',self.telegram.call_args.args[-1])
        self.assertNotIn('href=',self.telegram.call_args.args[-1])
        self.email.assert_not_called()

    def test_dry_run_blocks_all_transports(self):
        self.execute()
        with patch('report_digest.delivery_dry_run',return_value=True):
            digest.flush(self.store,self.start)
        self.upload.assert_not_called()
        self.telegram.assert_not_called()
        self.email.assert_not_called()


class MailTests(unittest.TestCase):
    def test_envelope_and_attachment(self):
        with patch.dict(os.environ,LINUX_MAILER_APP_CODE='dummy'),patch('smtplib.SMTP_SSL') as smtp:
            service=smtp.return_value.__enter__.return_value
            service.send_message.return_value={}
            channels.email('abc','Subject','Body',[('abc.txt',b'NASDAQ:AAPL\n')],channels.RECIPIENTS)
            message=service.send_message.call_args.args[0]
            self.assertEqual(message['From'],channels.SENDER)
            file=next(message.iter_attachments())
            self.assertEqual(file.get_filename(),'abc.txt')
            self.assertEqual(file.get_payload(decode=True),b'NASDAQ:AAPL\n')
