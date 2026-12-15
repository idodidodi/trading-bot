from unittest import TestCase
from unittest.mock import patch,MagicMock
import json
import os
from stock_report_data import market_caps
from stock_report_html import pages
from test_stock_reports import fixture


class ReportPageTests(TestCase):
    def test_supplement_keeps_primary_and_only_uses_valid_usd_values(self):
        primary={'source':'FMP','values':{'AAPL':{'usd':1234}}}
        rows=[('MSFT',345,'USD','stock','USD',None),('BAD',567,'EUR','stock','EUR',None),
              ('FUND',None,'USD','fund','USD',800),('NONE',None,'USD','stock','USD',42),
              ('ZERO',0,'USD','stock','USD',None),('AMB',42,'USD','stock','USD',None),
              ('AMB',32,'USD','stock','USD',None),('AAPL',999,'USD','stock','USD',None)]
        response=MagicMock()
        response.__enter__.return_value.read.return_value=json.dumps(dict(data=[
            dict(s='NASDAQ:'+r[0],d=r) for r in rows])).encode()
        with patch('stock_report_data._fmp_caps',return_value=primary),patch('urllib.request.urlopen',return_value=response) as fetch:
            result=market_caps({r[0] for r in rows})
        self.assertNotIn('AAPL',json.loads(fetch.call_args.args[0].data)['filter'][0]['right'])
        self.assertEqual(set(result['values']),{'AAPL','MSFT','FUND'})
        self.assertEqual(result['values']['AAPL']['usd'],1234)
        self.assertEqual(result['values']['MSFT']['usd'],345)
        self.assertEqual(result['values']['FUND']['aum'],800)
        self.assertNotIn('usd',result['values']['FUND'])

    def test_escaped_metadata_and_provisional_pages(self):
        run=fixture()
        run.update(mode='preclose',strategies=['pin-bars'],report_group={'id':'custom-stocks','label':'Custom Stocks'})
        run['rows']=[dict(ticker='AAPL',strategy='pin-bars',direction='bearish',name='</script><script>alert(1)',
                          sector='Tech',open=5,close=4,start=run['period']['start'],end=run['cutoff'])]
        run['coverage']=[dict(ticker='AAPL',strategy='pin-bars',reason='',limited_history=True,candles=170)]
        prefix=f'custom-stocks-weekly-{run["day"]}-preclose-'
        urls={prefix+s+'.pdf':'https://example.org/'+s+'.pdf?e=1&s=2' for s in ('coverage','pin-bars-bearish')}
        with patch.dict(os.environ,REPORT_SIGNING_KEY='x'*32):
            result=pages([run],urls,123)
        body=result[prefix+'pin-bars-bearish.pdf'].decode()
        self.assertNotIn('</script><script>',body)
        self.assertIn('PROVISIONAL',body)
        self.assertIn('BEARISH',body)
        self.assertIn('Snapshot',body)
        self.assertIn('coverage.html?',body)
        self.assertIn('pin-bars-bearish.pdf?e=1&amp;s=2',body)
        self.assertIn('Limited history',result[prefix+'coverage.pdf'].decode())
