"""TradingView companions; metadata never changes signal eligibility."""
import json
import os
import urllib.request

EXCHANGES = {'NASDAQ': 'NASDAQ', 'NYSE': 'NYSE', 'AMEX': 'AMEX',
             'ARCA': 'AMEX', 'NYSEARCA': 'AMEX', 'NYSE ARCA': 'AMEX',
             'BATS': 'BATS'}


def exchange_symbols(tickers):
    if not tickers:
        return {}
    key, secret = os.environ.get('ALPACA_API_KEY'), os.environ.get('ALPACA_SECRET_KEY')
    if not key or not secret:
        return {}
    request = urllib.request.Request(
        'https://paper-api.alpaca.markets/v2/assets?status=all&asset_class=us_equity',
        headers={'APCA-API-KEY-ID': key, 'APCA-API-SECRET-KEY': secret})
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            assets = json.load(response)
        result = {}
        for asset in assets:
            symbol, exchange = asset.get('symbol'), EXCHANGES.get(asset.get('exchange'))
            if symbol in tickers and exchange:
                # TradingView uses a dot for US share classes.
                result[symbol] = exchange + ':' + symbol.replace('-', '.')
        return result
    except (OSError, ValueError, TypeError, AttributeError):
        # Deliver reports even when supplementary exchange metadata is unavailable.
        return {}


def attachments(pdfs, symbols):
    docs = []
    for pdf in pdfs:
        docs.append(pdf)
        tickers = sorted(set(pdf['tickers']))
        missing = [t for t in tickers if t not in symbols]
        note = ' | TradingView tickers'
        if not tickers:
            note += ' | Empty list: no matching tickers'
        elif missing:
            note += ' | Exchange lookup unavailable; verify unprefixed symbols before import'
        docs.append(dict(filename=pdf['filename'][:-4]+'.txt', strategy=pdf['strategy'],
                         caption=pdf['caption']+note,
                         content=(','.join(symbols.get(t,t) for t in tickers)+'\n').encode('utf-8')))
    return docs
