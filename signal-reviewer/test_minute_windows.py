import unittest
from unittest.mock import patch

from minute_windows import disputed, MINUTE as M
from original_minutes import update, spot
from refresh import merge_history
from snapshot import attributes


class HistoryTests(unittest.TestCase):
    def test_find_dispute_and_stop_at_one_minute(self):
        candles = [[0, M, 100, 100, 100, 100], [M, 6*M, 100, 102, 99, 100]]
        for direction in ('bullish', 'bearish'):
            signal = dict(at=M, direction=direction)
            self.assertEqual(disputed(signal, candles, {}), (M, 6*M))
            minutes = [[M, 2*M, 100, 102, 99, 100]] + [
                [i*M, (i+1)*M, 100, 100, 100, 100] for i in range(2,6)]
            self.assertIsNone(disputed(signal, candles, {'1m':minutes}))
            self.assertEqual(disputed(signal, candles, {'1m':minutes[1:]}), (M, 6*M))

    @patch('original_minutes.alpaca')
    def test_sparse_prices_are_not_published_and_retries_are_bounded(self, fetch):
        feed = 'alpaca:Alpaca-sip-split:TEST'
        request = {feed:[(M, 3*M)]}
        fetch.return_value = [('TEST', M, [1,1,1,1])]
        cache = update(request, {}, {}, 4*M)
        update(request, cache, {}, 5*M)
        fetch.assert_called_once()
        merged = {}
        merge_history(merged, cache)
        self.assertEqual(merged,{})
        fetch.return_value.append(('TEST', 2*M, [1,1,1,1]))
        merge_history(merged, update(request, cache, {}, 65*M))
        self.assertEqual(len(merged[feed]['1m']),2)

    @patch('original_minutes.time.sleep')
    @patch('original_minutes.get')
    def test_spot_minute_requires_complete_pagination(self, get, sleep):
        get.return_value = {'error':[], 'result':{'last':'c','XRP/USD':[
            ['1',1,60],['2',2,61],['1.5',1,62],['3',1,120]]}}
        self.assertEqual(spot('XRP/USD',M,2*M),[('XRP/USD',M,[1,2,1,1.5])])
        with self.assertRaises(ValueError):
            spot('DOGE/USD',M,2*M)

    def test_indicator_fields(self):
        self.assertEqual(attributes(dict(wyckoff={'stage':'range','estimated':True},
            rules={'rsi_period':14,'private':'omit'})),
            dict(wyckoff_stage='range',wyckoff_estimated='Yes',rule_rsi_period=14))

    def test_only_allowlisted_values_are_sent(self):
        self.assertEqual(attributes(dict(asset='X', rsi1=0, rules={'x':1}, market={}, key='private')),
                         dict(asset='X', rsi1=0))
