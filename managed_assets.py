"""Versioned asset configuration; scanner.json is imported, never rewritten."""
import copy
import json
import re
import time

DEFAULTS = ['monthly', 'weekly', 'daily', '4h']
LOWER_TIMEFRAMES = ('5m', '15m', '30m')
SUPPORTED_TIMEFRAMES = DEFAULTS + ['1h', *LOWER_TIMEFRAMES]
LIMIT = 100
PROVIDERS = ('csv', 'twelvedata', 'kraken', 'oanda', 'tiingo', 'alpaca', 'fmp', 'yahoo', 'colmex')
SCAN_STRATEGIES = ['rsi', 'pin-bars', 'rsi-pb', 'ma-cross']
SUPPORTED_SCAN_STRATEGIES = SCAN_STRATEGIES + ['bb-pin-bars', 'candle-patterns']
TOKEN = re.compile(r'[A-Za-z0-9#_^=:.!/\-]{1,100}')


def initialize(db):
    db.require_table('managed_config')
    db.require_table('config_history')
    db.require_table('candle_cache')


def ensure(store, config):
    value = copy.deepcopy(config)
    for asset in value['assets']:
        asset.setdefault('timeframes', value.get('timeframes', DEFAULTS))
        asset.setdefault('enabled', True)
        asset.setdefault('scan_strategies', SCAN_STRATEGIES.copy())
        asset.setdefault('tradingview_symbol', '')
    value['ma_cross_defaults_applied'] = True
    for asset in value['assets']:
        if 'ma-cross' not in asset['scan_strategies']:
            asset['scan_strategies'].append('ma-cross')
    value['rsi_pb_defaults_applied'] = True
    for asset in value['assets']:
        if 'rsi' in asset['scan_strategies'] and 'rsi-pb' not in asset['scan_strategies']:
            asset['scan_strategies'].append('rsi-pb')
    with store.connect() as db:
        initialize(db)
        db.execute('INSERT INTO managed_config VALUES(1,1,0,%s) ON CONFLICT DO NOTHING', (json.dumps(value),))
    return get(store)


def get(store):
    migrate_rsi_pb(store)
    migrate_ma_cross(store)
    # Capture one cache snapshot: concurrent callers must not pair a response
    # with a different caller's configuration. Every read validates its content
    # against PostgreSQL; no TTL or stale fallback applies to scan eligibility.
    cached = getattr(store, '_managed_config_cache', None)
    with store.connect() as db:
        row = db.execute('''SELECT revision,applied_revision,
            sha256(convert_to(payload,'UTF8')),
            CASE WHEN sha256(convert_to(payload,'UTF8'))=%s THEN NULL ELSE payload END
            FROM managed_config WHERE id=1''', (cached[0] if cached else None,)).fetchone()
    if not row:
        raise ValueError('Asset configuration has not been initialized')
    config = cached[1] if row[3] is None else json.loads(row[3])
    store._managed_config_cache = (row[2], config)
    result=dict(revision=row[0], applied_revision=row[1], config=copy.deepcopy(config))
    for asset in result['config']['assets']:
        asset.setdefault('scan_strategies', SCAN_STRATEGIES.copy())
    return result


def migrate_rsi_pb(store):
    """One revisioned upgrade; explicit opt-outs survive every later restart."""
    with store.connect() as db:
        row = db.execute("SELECT payload::jsonb -> 'rsi_pb_defaults_applied' FROM managed_config WHERE id=1").fetchone()
        if not row or row[0]:
            return
        db.execute('SELECT pg_advisory_xact_lock(714269001)')
        row = db.execute('SELECT revision,applied_revision,payload FROM managed_config WHERE id=1').fetchone()
        config = json.loads(row[2])
        if config.get('rsi_pb_defaults_applied'):
            return
        for asset in config['assets']:
            strategies = asset.setdefault('scan_strategies',['rsi','pin-bars'])
            if 'rsi' in strategies and 'rsi-pb' not in strategies:
                strategies.append('rsi-pb')
        config['rsi_pb_defaults_applied'] = True
        revision,payload = row[0]+1,json.dumps(config)
        db.execute('UPDATE managed_config SET revision=%s,payload=%s WHERE id=1',(revision,payload))
        db.execute('INSERT INTO config_history VALUES(%s,%s,%s)',(revision,payload,time.time()))



def migrate_ma_cross(store):
    """Enable crosses once for existing assets; preserve subsequent opt-outs."""
    with store.connect() as db:
        row = db.execute("SELECT payload::jsonb -> 'ma_cross_defaults_applied' FROM managed_config WHERE id=1").fetchone()
        if not row or row[0]:
            return
        db.execute('SELECT pg_advisory_xact_lock(714269001)')
        row = db.execute('SELECT revision,payload FROM managed_config WHERE id=1').fetchone()
        if not row:
            return
        config = json.loads(row[1])
        if config.get('ma_cross_defaults_applied'):
            return
        for asset in config['assets']:
            strategies = asset.setdefault('scan_strategies', SCAN_STRATEGIES.copy())
            if 'ma-cross' not in strategies:
                strategies.append('ma-cross')
        config['ma_cross_defaults_applied'] = True
        revision, payload = row[0]+1, json.dumps(config)
        db.execute('UPDATE managed_config SET revision=%s,payload=%s WHERE id=1', (revision,payload))
        db.execute('INSERT INTO config_history VALUES(%s,%s,%s)', (revision,payload,time.time()))


def validate_asset(asset):
    if not isinstance(asset, dict) or not isinstance(asset.get('id'),str) or not TOKEN.fullmatch(asset['id']):
        raise ValueError('Invalid ticker')
    if asset.get('provider') not in PROVIDERS:
        raise ValueError('Select CSV, Twelve Data, Kraken, OANDA, Tiingo, Alpaca, FMP, Yahoo or Colmex')
    if type(asset.get('enabled')) is not bool:
        raise ValueError('Invalid enabled state')
    if 'market' in asset and asset['market'] not in (None, 'stock', 'stocks', 'equity', 'equities', 'etf', 'forex', 'crypto', 'index', 'indices', 'commodity', 'commodities', 'futures'):
        raise ValueError('Invalid asset market')
    strategies = asset.get('scan_strategies', SCAN_STRATEGIES)
    if not isinstance(strategies, list) or not strategies or any(s not in SUPPORTED_SCAN_STRATEGIES for s in strategies) or len(strategies) != len(set(strategies)):
        raise ValueError('Choose at least one supported scan strategy')
    frames=asset.get('timeframes')
    if not isinstance(frames,list) or not frames or any(f not in SUPPORTED_TIMEFRAMES for f in frames) or len(frames)!=len(set(frames)):
        raise ValueError('Choose at least one supported candle timeframe')
    limits = asset.get('strategy_timeframes', {})
    if (not isinstance(limits, dict) or any(s not in SUPPORTED_SCAN_STRATEGIES for s in limits)
            or any(not isinstance(fs, list) or not fs or any(f not in SUPPORTED_TIMEFRAMES for f in fs)
                   or len(fs) != len(set(fs)) for fs in limits.values())):
        raise ValueError('Invalid strategy timeframe limits')
    for key in ('symbol','exchange','tradingview_symbol'):
        value=asset.get(key,'')
        if not isinstance(value,str) or (value and not TOKEN.fullmatch(value)):
            raise ValueError(f'Invalid {key}')
    if asset.get('tradingview_symbol') and ':' not in asset['tradingview_symbol']:
        raise ValueError('TradingView symbol must include its exchange, e.g. NASDAQ:NVDA')
    overrides = asset.get('timeframe_providers', {})
    if not isinstance(overrides, dict) or any(f not in SUPPORTED_TIMEFRAMES or p not in ('twelvedata', 'kraken', 'oanda', 'tiingo', 'alpaca', 'fmp', 'yahoo', 'colmex') for f, p in overrides.items()):
        raise ValueError('Invalid timeframe providers')
    if (asset['provider'] == 'colmex' and any(p != 'colmex' for p in overrides.values())) or (asset['provider'] != 'colmex' and 'colmex' in overrides.values()):
        raise ValueError('Use Colmex as a dedicated primary provider with its exact broker symbol')
    if overrides and asset['provider'] == 'csv':
        raise ValueError('Timeframe provider overrides require an API feed')
    if asset['provider'] in ('kraken', 'oanda', 'tiingo') and 'twelvedata' in overrides.values():
        raise ValueError('Use Twelve Data as the primary feed and Kraken timeframe overrides for mixed venues')
    if asset['enabled'] and any(for_timeframe(asset, f)['provider'] != 'csv' for f in frames) and (not asset.get('symbol') or asset.get('feed_confirmed') is not True):
        raise ValueError('Confirm the exact provider symbol before enabling')
    from kraken_feed import validate_feed
    for frame in frames:
        if frame in LOWER_TIMEFRAMES and overrides.get(frame, asset['provider']) not in ('kraken', 'csv'):
            raise ValueError('5m, 15m and 30m candles require Kraken or CSV')
        if asset.get('timeframe_providers', {}).get(frame, asset['provider']) == 'alpaca' and asset['enabled']:
            from alpaca_feed import supported
            if not supported(asset):
                raise ValueError('Alpaca requires a confirmed US equity or ETF feed')
        feed = for_timeframe(asset, frame)
        if feed['provider'] == 'kraken' and asset['enabled']:
            if asset['provider'] == 'kraken' and asset.get('exchange') != 'Kraken':
                raise ValueError('Select Kraken as the provider exchange')
            validate_feed(feed, frame)
        if feed['provider'] == 'oanda' and asset['enabled']:
            from oanda_feed import validate_feed as validate_oanda
            if asset['provider'] == 'oanda' and asset.get('exchange') != 'OANDA':
                raise ValueError('Select OANDA as the provider exchange')
            validate_oanda(feed, frame)

        if feed['provider'] == 'colmex' and asset['enabled']:
            from colmex_feed import validate_feed as validate_colmex
            validate_colmex(feed, frame)

        if feed['provider'] == 'yahoo' and asset['enabled']:
            from yahoo_feed import validate_feed as validate_yahoo
            validate_yahoo(feed, frame)

        if feed['provider'] == 'fmp' and asset['enabled']:
            from fmp_feed import validate_feed as validate_fmp
            validate_fmp(feed, frame)

        if feed['provider'] == 'tiingo' and asset['enabled']:
            from tiingo_feed import validate_feed as validate_tiingo
            if asset['provider'] == 'tiingo' and asset.get('exchange') != 'Tiingo':
                raise ValueError('Select Tiingo as the provider exchange')
            validate_tiingo(feed, frame)


def for_timeframe(asset, timeframe):
    """Resolve an explicitly selected provider while retaining feed identity."""
    feed = dict(asset)
    feed['provider'] = asset.get('timeframe_providers', {}).get(timeframe, asset['provider'])
    if feed['provider'] == 'alpaca':
        from alpaca_feed import fallback_asset, supported
        if supported(asset):
            feed = fallback_asset(asset, timeframe)
        if asset['provider'] == 'alpaca':
            feed['tradingview_symbol'] = asset.get('tradingview_symbol', '')
    if feed['provider'] == 'kraken':
        feed['exchange'] = 'Kraken'
        # A mapping for the primary venue is not a verified Kraken chart mapping.
        if asset['provider'] != 'kraken':
            feed['tradingview_symbol'] = ''
    if feed['provider'] == 'oanda':
        import os
        feed['exchange'] = 'OANDA-' + os.environ.get('OANDA_ENVIRONMENT', 'practice')
        if asset['provider'] != 'oanda':
            feed['tradingview_symbol'] = ''
    if feed['provider'] == 'tiingo':
        feed['exchange'] = 'Tiingo-UTC'
        if asset['provider'] != 'tiingo':
            feed['tradingview_symbol'] = ''
    return feed


def change(store, body):
    if not isinstance(body,dict) or type(body.get('revision')) is not int:
        raise ValueError('Expected configuration revision')
    with store.connect() as db:
        db.execute('SELECT pg_advisory_xact_lock(714269001)')
        row=db.execute('SELECT revision,payload FROM managed_config WHERE id=1').fetchone()
        if not row or row[0]!=body['revision']:
            raise LookupError('Assets changed in another session. Reload before saving.')
        config=json.loads(row[1]);assets=config['assets'];results=[]
        old_assets=copy.deepcopy(assets)
        if body.get('action')=='bulk':
            text=body.get('tickers')
            if not isinstance(text,str) or len(text)>10000:
                raise ValueError('Enter a comma-separated list, up to 100 tickers')
            tokens=list(dict.fromkeys(t.strip().upper() for t in text.split(',') if t.strip()))
            if not tokens or len(tokens)>LIMIT:raise ValueError('Enter 1–100 tickers')
            known={a['id'].upper() for a in assets}
            for token in tokens:
                if not TOKEN.fullmatch(token):results.append(dict(ticker=token,status='invalid'));continue
                if token in known:results.append(dict(ticker=token,status='already added'));continue
                if len(assets)>=LIMIT:results.append(dict(ticker=token,status='asset limit reached'));continue
                # New entries remain drafts until their actual data feed is configured.
                assets.append(dict(id=token,provider='csv',path='data/candles/{asset}-{timeframe}.csv',enabled=False,timeframes=DEFAULTS.copy(),tradingview_symbol=''))
                known.add(token);results.append(dict(ticker=token,status='added as disabled draft'))
        elif body.get('action')=='remove':
            ticker=body.get('ticker')
            if not isinstance(ticker,str) or not TOKEN.fullmatch(ticker):raise ValueError('Select a valid asset')
            index=next((i for i,a in enumerate(assets) if a['id']==ticker),None)
            if index is None:raise ValueError('Asset was already removed')
            assets.pop(index)
            results=[dict(ticker=ticker,status='removed from assets; stored history was retained')]
        elif body.get('action')=='save':
            incoming=body.get('asset');validate_asset(incoming)
            index=next((i for i,a in enumerate(assets) if a['id']==incoming['id']),None)
            if index is None:raise ValueError('Add the ticker before editing it')
            current=assets[index]
            validate_asset(current | incoming)
            # Do not accept arbitrary file paths, credentials or unknown scanner fields.
            for key in ('provider','enabled','timeframes','symbol','exchange','tradingview_symbol','feed_confirmed','timeframe_providers','scan_strategies','market'):
                if key in incoming:current[key]=incoming[key]
            if current['provider'] == 'yahoo':
                current.pop('unavailable_reason', None)
            current.setdefault('path','data/candles/{asset}-{timeframe}.csv')
            results=[dict(ticker=current['id'],status='saved')]
        else:raise ValueError('Invalid asset operation')
        from rsi_pb import cancel_changed
        cancel_changed(db,old_assets,config)
        from candle_pattern_runtime import cancel_changed as cancel_patterns
        cancel_patterns(db, old_assets, config)
        payload=json.dumps(config);revision=row[0]+1
        db.execute('UPDATE managed_config SET revision=%s,payload=%s WHERE id=1',(revision,payload))
        db.execute('INSERT INTO config_history VALUES(%s,%s,%s)',(revision,payload,time.time()))
        applied=db.execute('SELECT applied_revision FROM managed_config WHERE id=1').fetchone()[0]
    return get(store)|dict(results=results)


def effective(store, fallback):
    with store.connect() as db:
        exists=db.execute("SELECT 1 FROM information_schema.tables WHERE table_schema=current_schema() AND table_name='managed_config'").fetchone()
    if not exists:return fallback,None
    try:state=get(store)
    except ValueError:return fallback,None
    return state['config'],state['revision']


def cache_candles(store, asset, timeframe, candles):
    feed=f"{asset['provider']}:{asset.get('exchange') or 'configured'}:{asset.get('symbol') or asset['id']}"
    from local_cache import publish_candles
    publish_candles(store, 'candle_cache',
        ((feed,asset['id'],timeframe,c.start,c.end,c.open,c.high,c.low,c.close) for c in candles))
