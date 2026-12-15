import unittest
from unittest.mock import patch

from public_prices import fetch, update


class PublicPrices(unittest.TestCase):
    @patch("public_prices.prices")
    def test_spot_excludes_provisional_and_rejects_wrong_pair(self, get):
        get.return_value = {"result": {"last": 123, "XRP/USD": [
            [60, "1", "2", "1", "2"], [120, "2", "3", "1", "1"]]}, "error": []}
        self.assertEqual(fetch("XRP/USD", 1, 180000), [[60000, 120000, 1, 2, 1, 2]])
        with self.assertRaises(ValueError):
            fetch("DOGE/USD", 1, 180000)

    @patch("public_prices.prices")
    def test_perpetual_uses_trade_candles_and_rejects_future(self, get):
        get.return_value = {"candles": [
            dict(time=t, open=10, high=11, low=9, close=10) for t in [60000, 120000]]}
        self.assertEqual(fetch("PF_NEARUSD", 1, 150000), [[60000, 120000, 10, 11, 9, 10]])
        self.assertIn("/trade/PF_NEARUSD/1m?", get.call_args.args[0])

    @patch("public_prices.time.sleep")
    @patch("public_prices.prices", side_effect=TimeoutError())
    def test_unavailable_source_preserves_previous_bars(self, get, sleep):
        feed = "kraken:Kraken:PF_NEARUSD"
        row = [60000, 120000, 10, 11, 9, 10]
        cache = {feed: {"1m": [row]}}
        update(cache, 180000)
        self.assertEqual(cache[feed]["1m"], [row])
