"""Kraken multi-collateral perpetual trade candles, separate from spot history."""
from datetime import datetime, timezone
import json
import math
import time
import urllib.error
import urllib.request

SYMBOL = 'PF_NEARUSD'
RESOLUTIONS = {'1m':'1m','5m':'5m','15m':'15m','30m':'30m','1h':'1h',
               '4h':'4h','daily':'1d','weekly':'1w','monthly':'1d'}
MINUTES = {'1m':1,'5m':5,'15m':15,'30m':30,'1h':60,'4h':240,'daily':1440,'weekly':10080}


def selected(asset):
    return asset.get('symbol') == SYMBOL


def validate(asset, timeframe):
    if not selected(asset) or asset.get('exchange') != 'Kraken' or asset.get('feed_confirmed') is not True:
        raise ValueError('Confirm Kraken multi-collateral perpetual PF_NEARUSD')
    if timeframe not in RESOLUTIONS:
        raise ValueError('Unsupported Kraken futures timeframe')


def month_end(start):
    dt = datetime.fromtimestamp(start / 1000, timezone.utc)
    return int(dt.replace(year=dt.year + (dt.month == 12), month=dt.month % 12 + 1, day=1).timestamp()*1000)


def monthly(bars, volumes, now):
    from scanner import Candle
    groups = {}
    for bar in bars:
        dt = datetime.fromtimestamp(bar.start/1000, timezone.utc)
        start = int(dt.replace(day=1).timestamp()*1000)
        groups.setdefault(start, []).append(bar)
    result, totals = [], {}
    for start, days in sorted(groups.items()):
        end = month_end(start)
        if end > now:
            continue
        # Never turn a partial inception month or missing daily rows into a full bar.
        expected = list(range(start, end, 86400000))
        if [b.start for b in days] != expected:
            if start == min(groups) and days[0].start != start:
                continue
            raise ValueError('Incomplete Kraken futures calendar month')
        result.append(Candle(start,end,days[0].open,max(b.high for b in days),
                             min(b.low for b in days),days[-1].close))
        totals[start] = sum(volumes[b.start] for b in days)
    return result, totals


def fetch(asset, timeframe, now=None):
    from scanner import Candle, ProviderCandles, check_candles
    from kraken_feed import pace_public_request, cooldown
    validate(asset, timeframe)
    now = int(time.time()*1000) if now is None else now
    resolution = RESOLUTIONS[timeframe]
    count = 2500 if timeframe == 'monthly' else 720
    url = f'https://futures.kraken.com/api/charts/v1/trade/{SYMBOL}/{resolution}?count={count}&to={now//1000}'
    try:
        pace_public_request()
        with urllib.request.urlopen(url, timeout=25) as response:
            data = json.load(response)
    except urllib.error.HTTPError as exc:
        code = exc.code
        exc.close()
        if code == 429:
            cooldown()
        raise ValueError('Kraken futures request failed; retry without spot fallback') from None
    if not isinstance(data, dict) or not isinstance(data.get('candles'), list):
        raise ValueError('Invalid Kraken futures candle response')
    duration = MINUTES['daily' if timeframe == 'monthly' else timeframe]*60000
    bars, volumes = [], {}
    try:
        for row in data['candles']:
            start = row['time']
            if type(start) is not int or start <= 0 or start % 60000:
                raise ValueError('Invalid Kraken futures timestamp')
            bar = Candle(start,start+duration,*(float(row[k]) for k in ('open','high','low','close')))
            volume = float(row['volume'])
            if not math.isfinite(volume) or volume < 0:
                raise ValueError('Invalid Kraken futures volume')
            bars.append(bar)
            volumes[start] = volume
        bars = check_candles(bars,now)
    except (KeyError,TypeError,OverflowError):
        raise ValueError('Invalid Kraken futures candle response') from None
    if timeframe == 'monthly':
        bars,volumes = monthly(bars,volumes,now)
        dt = datetime.fromtimestamp(now/1000,timezone.utc).replace(day=1,hour=0,minute=0,second=0,microsecond=0)
        next_close = month_end(int(dt.timestamp()*1000))
    elif bars:
        next_close = bars[-1].end+duration
    else:
        next_close = now+60000
    result = ProviderCandles(bars,['Kraken multi-collateral perpetual PF_NEARUSD; trade prices; closed candles only'])
    result.volumes = {b.start:volumes[b.start] for b in bars}
    result.next_close_at = next_close
    return result
