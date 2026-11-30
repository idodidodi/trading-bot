"""Installation routing cache and durable per-alert destinations. No bot secrets."""
import json
import os
import re
from threading import RLock
import urllib.request

_cache_lock = RLock()

ROUTES = ('general', 'other-signals',) + tuple(f'{m}.{s}' for m in ('forex', 'crypto', 'stocks', 'other') for s in ('rsi', 'pin-bars', 'rsi-pb'))


class CandlePatternRouteUnavailable(RuntimeError):
    """An unset or changed market Pin-Bars route must never replay elsewhere."""


def candle_pattern_event(event, payload=None, notification_key=None):
    return ((notification_key or '').startswith('candle-patterns:')
            or (event or '').startswith('notification:candle-patterns:')
            or (payload or {}).get('strategy') == 'candle-patterns')


def remember_candle_pattern(db, event, market, signal=None):
    """Snapshot the asset-type Pin-Bars group; unset means findings only.

    Call in the same transaction as the queue insert. No notification is retained
    for later replay when the group is first configured.
    """
    initialize(db)
    value = db.execute('SELECT bot_runtime.read_routes()').fetchone()[0]
    if market in (None, '', 'unknown'):
        market = recover(db, signal or {}) or 'unknown'
    chat = validate(value['routes'])[market_group(market) + '.pin-bars']
    if not chat:
        return False
    row = db.execute('''INSERT INTO telegram_event_routes(event,market,strategy,chat,general)
        VALUES(%s,%s,'candle-patterns',%s,'') ON CONFLICT(event) DO NOTHING
        RETURNING chat''', (event,market,chat)).fetchone()
    if row is None:
        row = db.execute('SELECT chat FROM telegram_event_routes WHERE event=%s', (event,)).fetchone()
    return row == (chat,)


def is_candle_pattern_event(store, event, payload=None, notification_key=None):
    if candle_pattern_event(event, payload, notification_key):
        return True
    with store.connect() as db:
        row = db.execute('SELECT strategy FROM telegram_event_routes WHERE event=%s', (event,)).fetchone()
    return row == ('candle-patterns',)


def validate(routes):
    if not isinstance(routes, dict) or set(routes) - set(ROUTES):
        raise ValueError('Invalid Telegram routes')
    if any(not isinstance(v, str) or (v and not re.fullmatch(r'-?[1-9][0-9]{0,19}', v)) for v in routes.values()):
        raise ValueError('Chat IDs must be numeric strings, including any leading minus sign')
    return {key: routes.get(key, '') for key in ROUTES}


def initialize(db):
    db.require_table('telegram_routes')
    db.require_table('telegram_event_routes')


def read(store):
    with store.connect() as db:
        value = db.execute('SELECT bot_runtime.read_routes()').fetchone()[0]
        row = (value['revision'],value['routes'])
    return dict(revision=row[0], routes=validate(row[1])) if row else dict(revision=0, routes=validate({}))


def refresh(store):
    return read(store)


def remember(db, event, market, strategy):
    initialize(db)
    db.execute('INSERT INTO telegram_event_routes(event,market,strategy) VALUES(%s,%s,%s) ON CONFLICT DO NOTHING',
               (event, market, strategy))


def market_group(market):
    return {'forex': 'forex', 'crypto': 'crypto', 'stock': 'stocks', 'stocks': 'stocks',
            'equity': 'stocks', 'equities': 'stocks', 'etf': 'stocks'}.get(market, 'other')


def recover(db, payload):
    if payload.get('market') not in (None, '', 'unknown'):
        return payload['market']
    exists = db.execute("SELECT 1 FROM information_schema.tables WHERE table_schema=current_schema() AND table_name='managed_config'").fetchone()
    row = db.execute('SELECT payload FROM managed_config WHERE id=1').fetchone() if exists else None
    for asset in json.loads(row[0]).get('assets', []) if row else []:
        source = f"{asset['provider']}:{asset.get('exchange') or 'configured'}:{asset.get('symbol') or asset['id']}"
        if payload.get('asset') == asset['id'] or payload.get('symbol') in (asset['id'], source):
            if asset.get('market') not in (None, '', 'unknown'):
                return asset['market']
    # Rotating US stock feeds may no longer be in configured assets.
    if payload.get('symbol', '').startswith('alpaca:') or payload.get('source','').startswith('alpaca:'):
        return 'stock'
    return payload.get('market') or None


def select(store, event, general, payload=None, notification_key=None, *, allow_missing=False):
    routes = read(store)['routes']
    with store.connect() as db:
        initialize(db)
        db.execute('SELECT pg_advisory_xact_lock(714269001)')
        row = db.execute('SELECT market,strategy,chat,general FROM telegram_event_routes WHERE event=%s', (event,)).fetchone()
        if candle_pattern_event(event, payload, notification_key) or (row and row[1] == 'candle-patterns'):
            chat = routes[market_group(row[0] if row else None) + '.pin-bars']
            # Never trust an old shared-route cache or resolve pre-configuration
            # history into a newly selected group. Only an enqueue-time snapshot
            # matching the current market Pin-Bars route can be delivered.
            if not chat or not row or row[1] != 'candle-patterns' or row[2] != chat or row[3] != '':
                raise CandlePatternRouteUnavailable('Asset-type Pin-Bars group is unset or changed; notification suppressed')
            return chat, ''
        if row and row[2] is not None:
            return row[2], row[3]
        market, strategy = (row[0], row[1]) if row else (None, None)
        if payload is not None and market in (None, '', 'unknown'):
            prefix = (notification_key or '').partition(':')[0]
            recovered_strategy = prefix if prefix in ('pin-bars','bb-pin-bars','trend-pin-bars','rsi-pb','ma-cross') else 'rsi'
            strategy, market = strategy or recovered_strategy, recover(db, payload)
        if notification_key and (not strategy or market in (None, '', 'unknown')):
            prefix, _, key = notification_key.partition(':')
            if prefix in ('pin-bars', 'bb-pin-bars', 'trend-pin-bars', 'rsi-pb', 'ma-cross'):
                table = {'trend-pin-bars': 'trend_pin_bar_signals', 'pin-bars': 'pin_bar_signals', 'bb-pin-bars': 'bb_pin_bar_signals','rsi-pb':'rsi_pb_signals','ma-cross':'ma_cross_signals'}[prefix]
                exists = db.execute('SELECT 1 FROM information_schema.tables WHERE table_schema=current_schema() AND table_name=%s', (table,)).fetchone()
                signal = db.execute(f'SELECT payload FROM {table} WHERE id=%s', (key,)).fetchone() if exists else None
                if signal:
                    strategy, market = prefix, recover(db, json.loads(signal[0]))
        fallback = routes['general'] or general
        route = f'{market_group(market)}.{"pin-bars" if strategy in ("pin-bars", "bb-pin-bars", "trend-pin-bars") else "rsi-pb" if strategy=="rsi-pb" else "rsi"}' if strategy and market else 'general'
        if strategy == 'ma-cross':
            route, fallback = 'other-signals', ''
        chat = routes.get(route) or fallback
        if not chat and not allow_missing:
            raise RuntimeError('Configure the Other Signals Telegram destination' if strategy == 'ma-cross' else 'Configure a General Telegram destination')
        db.execute('INSERT INTO telegram_event_routes VALUES(%s,%s,%s,%s,%s) ON CONFLICT(event)\n            DO UPDATE SET market=excluded.market,strategy=excluded.strategy,chat=excluded.chat,general=excluded.general', (event, market, strategy, chat, fallback))
        return chat, fallback


def signal_timeframe(store, payload=None, notification_key=None):
    """Read structured signal metadata, including notifications queued before upgrade."""
    if payload is not None:
        return payload.get('timeframe')
    strategy, _, key = (notification_key or '').partition(':')
    table = {'trend-pin-bars': 'trend_pin_bar_signals', 'pin-bars': 'pin_bar_signals', 'bb-pin-bars': 'bb_pin_bar_signals',
             'rsi-pb': 'rsi_pb_signals', 'ma-cross': 'ma_cross_signals'}.get(strategy)
    if not table:
        return None  # Reports, summaries and connection tests are not signal alerts.
    with store.connect() as db:
        row = db.execute(f'SELECT payload FROM {table} WHERE id=%s', (key,)).fetchone()
    if not row:
        raise RuntimeError('Signal metadata unavailable for Telegram timeframe check')
    return json.loads(row[0]).get('timeframe')


def deliver_routed(store, token, general, text, event, send, silent=False, payload=None, notification_key=None):
    if is_candle_pattern_event(store, event, payload, notification_key):
        # Candle patterns reuse only the selected asset-type Pin-Bars group.
        # Do not add portfolio/subscription/personal copies or reroute retries.
        from candle_pattern_runtime import delivery_eligible
        with store.connect() as db:
            key = notification_key or (event[13:] if event.startswith('notification:') else '')
            if not delivery_eligible(db, key):
                return 'suppressed'
        try:
            chat, _ = select(store, event, general, payload, notification_key)
        except CandlePatternRouteUnavailable:
            return 'suppressed'
        from telegram_delivery import deliver
        from telegram_checklist import group_dismissal_enabled
        from functools import partial
        group_send = partial(send, dismissal_user_id=0) if group_dismissal_enabled() else send
        return deliver(store, token, chat, text, event, group_send, silent=silent)
    from telegram_portfolio import deliver_portfolio
    from telegram_delivery import DeliveryPending
    from postgres_store import WorkerOwned, RETRYABLE
    portfolio_pending = None
    try:
        deliver_portfolio(store, token, text, event, send, silent=silent,
                          payload=payload, notification_key=notification_key)
    except (WorkerOwned, *RETRYABLE):
        raise
    except RuntimeError as exc:
        # A portfolio outage must not prevent the existing groups' copies.
        portfolio_pending = exc
    from telegram_asset_subscriptions import deliver_subscriptions
    if (notification_key or '').startswith('trend-pin-bars:'):
        with store.connect() as db:
            row=db.execute('SELECT payload FROM trend_pin_bar_signals WHERE id=%s',(notification_key.split(':',1)[1],)).fetchone()
        if not row:raise RuntimeError('Trend pin-bar metadata unavailable')
        payload=json.loads(row[0])
        if payload.get('setup')!='trend_pullback':return 'suppressed'
    if signal_timeframe(store, payload, notification_key) == '5m':
        # Explicit asset subscriptions are the sole exception to the broad 5m mute.
        deliver_subscriptions(store, token, text, event, send, silent=silent, payload=payload)
        return 'suppressed'
    from telegram_delivery import deliver, DeliveryPending
    from platform_app import TelegramDestinationError
    chat, fallback = select(store, event, general, payload, notification_key,
                            allow_missing=bool(payload and payload.get('asset')=='NEARUSD'))
    from telegram_checklist import group_dismissal_enabled
    from functools import partial
    # Zero selects shared-group dismissal; personal deliveries stay owner-bound.
    group_send = partial(send, dismissal_user_id=0) if group_dismissal_enabled() else send
    from near_alerts import allows_destination
    policy_payload=payload
    policy_strategy='rsi'
    if notification_key:
        prefix,_,key=notification_key.partition(':')
        table={'trend-pin-bars':'trend_pin_bar_signals','pin-bars':'pin_bar_signals','bb-pin-bars':'bb_pin_bar_signals'}.get(prefix)
        if table:
            with store.connect() as db:
                record=db.execute(f'SELECT payload FROM {table} WHERE id=%s',(key,)).fetchone()
            if record:
                policy_payload=json.loads(record[0]);policy_payload.setdefault('asset',policy_payload.get('symbol'))
                policy_strategy=prefix
    try:
        outcome = (deliver(store, token, chat, text, event, group_send, silent=silent)
                   if chat and allows_destination(store,chat,policy_payload,policy_strategy) else 'suppressed')
    except TelegramDestinationError:
        if not fallback or fallback == chat:
            raise
        with store.connect() as db:
            db.execute('UPDATE telegram_event_routes SET chat=%s WHERE event=%s', (fallback, event))
        store.log('Telegram destination unavailable', 'Alert routed to General')
        outcome = (deliver(store, token, fallback, text, event, group_send, silent=silent)
                   if allows_destination(store,fallback,policy_payload,policy_strategy) else 'suppressed')
    from telegram_personal import deliver_personal
    if not (notification_key or '').startswith('telegram-demo:'):
        # Attempt personal copies even when the dedicated group needs a retry.
        pending = None
        try:
            deliver_subscriptions(store, token, text, event, send, silent=silent, payload=payload)
        except DeliveryPending as exc:
            pending = exc
        if payload and not notification_key and payload.get('divergence_type') != 'hidden':
            from chasing_runtime import enroll_automatic
            enroll_automatic(store,payload)
        deliver_personal(store, token, text, event, send, silent=silent, payload=policy_payload)
        if pending:raise pending
    if portfolio_pending:
        raise DeliveryPending('Portfolio delivery needs retry') from portfolio_pending
    return outcome
