"""Read-only Companion coverage. No dependency on the demo trading roster."""
BASES = 'ADA BCH DOT ETH ICP ONDO SUI TAO TIA TRUMP WLFI XAUT'.split()
SYMBOLS = tuple('PF_' + base + 'USD' for base in BASES)
SOURCES = tuple('kraken:Kraken:' + symbol for symbol in SYMBOLS)
STRATEGIES = ['rsi', 'pin-bars', 'rsi-pb', 'ma-cross', 'bb-pin-bars', 'trend-pin-bars']
FRAMES = ['weekly', 'daily', '4h', '1h']


def log_only(asset):
    return asset.get('provider') == 'kraken' and asset.get('symbol') in SYMBOLS


def enroll(config, validate):
    assets = config['assets']
    for symbol in SYMBOLS:
        if any(a['id'] == symbol or log_only(a) and a['symbol'] == symbol for a in assets):
            raise ValueError('Duplicate contract: ' + symbol)
        asset = dict(id=symbol, symbol=symbol, provider='kraken', exchange='Kraken',
                     enabled=True, companion_log_only=True, feed_confirmed=True, market='crypto',
                     timeframes=FRAMES.copy(), scan_strategies=STRATEGIES.copy(),
                     timeframe_providers={}, tradingview_symbol='')
        validate(asset)
        assets.append(asset)


def activate(db, expected):
    import json
    import time
    from managed_assets import validate_asset
    db.execute('SELECT pg_advisory_xact_lock(714269001)')
    revision, applied, payload = db.execute(
        'SELECT revision,applied_revision,payload FROM managed_config WHERE id=1 FOR UPDATE'
    ).fetchone()
    if revision != expected or revision != applied:
        raise ValueError('Review changed scanner configuration before applying')
    config = json.loads(payload)
    enroll(config, validate_asset)
    encoded = json.dumps(config)
    db.execute('UPDATE managed_config SET revision=%s,payload=%s WHERE id=1', (revision+1, encoded))
    db.execute('INSERT INTO config_history VALUES(%s,%s,%s)', (revision+1, encoded, time.time()))
