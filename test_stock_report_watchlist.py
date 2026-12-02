import json
import unittest
from unittest.mock import patch, MagicMock
from stock_report_watchlist import attachments, exchange_symbols
from test_stock_reports import fixture
import stock_reports


class WatchlistTests(unittest.TestCase):
    def test_companions_follow_pdfs_and_only_contain_their_own_symbols(self):
        run=fixture();run['strategies']=['pin-bars']
        row=dict(ticker='AAPL',name='Apple',sector='Tech',strategy='pin-bars',direction='bullish',
                 start=run['period']['start'],end=run['cutoff'],open=1,close=2)
        run['rows']=[row,row,row|dict(ticker='MSFT',direction='bearish')]
        run['coverage']=[dict(ticker='BAD',strategy='pin-bars',reason='Unavailable')]
        pdfs=stock_reports.artifacts(run)
        docs=attachments(pdfs,{'AAPL':'NASDAQ:AAPL','MSFT':'NASDAQ:MSFT','BAD':'NYSE:BAD'})
        self.assertEqual([d['content'] for d in docs[1::2]],
                         [b'NASDAQ:AAPL\n',b'NASDAQ:MSFT\n',b'NYSE:BAD\n'])
        for pdf,txt in zip(docs[::2],docs[1::2]):
            self.assertEqual(txt['filename'],pdf['filename'][:-4]+'.txt')
            self.assertEqual(txt['strategy'],pdf['strategy'])
        self.assertEqual(docs[::2],pdfs)

    def test_empty_and_unresolved_symbols_are_explicit_without_fake_tickers(self):
        pdf=dict(filename='test.pdf',strategy=None,caption='No matches',content=b'pdf',tickers=[])
        self.assertEqual(attachments([pdf],{})[1]['content'],b'\n')
        txt=attachments([pdf|dict(tickers=['ZZZ','ZZZ'])],{})[1]
        self.assertEqual(txt['content'],b'ZZZ\n')
        self.assertIn('verify unprefixed',txt['caption'])

    def test_exchange_mapping_and_failure_are_metadata_only(self):
        assets=[dict(symbol='AAPL',exchange='NASDAQ'),dict(symbol='BRK.B',exchange='NYSE'),
                dict(symbol='SPY',exchange='ARCA'),dict(symbol='UNKNOWN',exchange='OTHER')]
        response=MagicMock();response.__enter__.return_value.read.return_value=json.dumps(assets).encode()
        with patch.dict('os.environ',{'ALPACA_API_KEY':'test','ALPACA_SECRET_KEY':'test'}), \
             patch('urllib.request.urlopen',return_value=response):
            self.assertEqual(exchange_symbols({'AAPL','BRK.B','SPY','UNKNOWN'}),
                             {'AAPL':'NASDAQ:AAPL','BRK.B':'NYSE:BRK.B','SPY':'AMEX:SPY'})
        with patch('urllib.request.urlopen',side_effect=OSError):
            self.assertEqual(exchange_symbols({'AAPL'}),{})

    def test_txt_multipart_content_type(self):
        from telegram_documents import send_document
        response=MagicMock();response.__enter__.return_value.read.return_value=b'{"ok":true,"result":{"message_id":3}}'
        with patch('urllib.request.urlopen',return_value=response) as upload:
            self.assertEqual(send_document('test','123','Watchlist','report.txt',b'NASDAQ:AAPL\n'),3)
        self.assertIn(b'Content-Type: text/plain; charset=utf-8',upload.call_args.args[0].data)
