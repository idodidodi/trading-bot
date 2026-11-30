"""Candle-pattern context and eligibility; no external effects or extra feeds."""
import json


def reconcile(db, matches, candles, feed, cutoff):
    """Advance saved pending setups, never replace them with a rolling re-seed."""
    from candle_patterns import advance
    identities = list({signal['setup_id'] for signal in matches})
    rows = db.execute('''SELECT p.payload FROM candle_pattern_signals p
        WHERE p.payload::jsonb->>'scan_feed'=%s AND
        (p.payload::jsonb->>'setup_id'=ANY(%s) OR
         (p.payload::jsonb->>'stage'='candidate' AND NOT EXISTS (
           SELECT 1 FROM candle_pattern_signals t
           WHERE t.payload::jsonb->>'scan_feed'=p.payload::jsonb->>'scan_feed'
             AND t.payload::jsonb->>'setup_id'=p.payload::jsonb->>'setup_id'
             AND t.payload::jsonb->>'stage'<>'candidate')))''', (feed, identities)).fetchall()
    saved = [json.loads(row[0]) for row in rows]
    known = {signal['setup_id'] for signal in saved}
    terminal = {signal['setup_id'] for signal in saved if signal['stage'] != 'candidate'}
    result = [signal for signal in matches if signal['setup_id'] not in known]
    for setup in saved:
        if setup['stage'] != 'candidate' or setup['setup_id'] in terminal:
            continue
        following = [bar for bar in candles if bar.start >= setup['pattern_closed_at']]
        event = advance(setup, following)
        if event and event['event_at'] > cutoff:
            result.append(event)
    return sorted(result, key=lambda signal: (signal['event_at'], signal['stage'] != 'candidate'))


def source_for(asset):
    return f"{asset['provider']}:{asset.get('exchange') or 'configured'}:{asset.get('symbol') or asset['id']}"


def enrich_context(db, signal, asset, rules):
    from candle_patterns import trend_context
    from managed_assets import for_timeframe
    from scanner import Candle
    signal = dict(signal, selection_revision=asset.get('_pattern_config_revision'))
    frame = {'1h': '4h', '4h': 'daily'}[signal['timeframe']]
    higher = for_timeframe(asset.get('_pattern_context_asset', asset), frame)
    rows = db.execute('''SELECT start,"end",open,high,low,close FROM candle_cache
        WHERE feed=%s AND timeframe=%s AND "end"<=%s ORDER BY start DESC LIMIT 250''',
        (source_for(higher), frame, signal['event_at'])).fetchall()
    bars = [Candle(*r) for r in reversed(rows)]
    period = (4 if frame == '4h' else 24) * 3600000
    context = dict(timeframe=frame, trend='unavailable', reason='No sufficiently recent cached higher-timeframe history')
    if len(bars) >= rules['slow'] and signal['event_at'] - bars[-1].end <= 2 * period:
        context = trend_context(bars, rules) | dict(timeframe=frame, source=source_for(higher))
    signal['higher_timeframe_context'] = context
    return signal


def delivery_eligible(db, notification_key):
    prefix, _, key = (notification_key or '').partition(':')
    if prefix != 'candle-patterns' or not key:
        return False
    row = db.execute('SELECT payload FROM candle_pattern_signals WHERE id=%s', (key,)).fetchone()
    config = db.execute('SELECT revision,payload FROM managed_config WHERE id=1').fetchone()
    if not row or not config:
        return False
    signal = json.loads(row[0])
    if signal.get('stage') != 'confirmed':
        return False
    if signal.get('selection_revision') is not None and signal['selection_revision'] != config[0]:
        return False
    from managed_assets import for_timeframe
    configuration = json.loads(config[1])
    for asset in configuration.get('assets', []):
        if asset['id'] != signal['symbol']:
            continue
        feed = for_timeframe(asset, signal['timeframe'])
        source_matches = source_for(feed) == signal['source']
        if not source_matches and feed['provider'] == 'twelvedata' and configuration.get('alpaca_rate_limit_fallback', True):
            from alpaca_feed import supported
            source_matches = supported(feed) and source_for(for_timeframe(
                feed | dict(provider='alpaca', timeframe_providers={}), signal['timeframe'])) == signal['source']
        return (asset.get('enabled', True) and 'candle-patterns' in asset.get('scan_strategies', [])
                and signal['timeframe'] in asset.get('timeframes', configuration.get('timeframes', []))
                and signal['timeframe'] in asset.get('strategy_timeframes', {}).get(
                    'candle-patterns', asset.get('timeframes', configuration.get('timeframes', [])))
                and source_matches)
    return False


def cancel_changed(db, old_assets, config):
    """Cancel queued copies immediately on local asset edits; send rechecks too."""
    if old_assets == config.get('assets', []):
        return
    if not db.execute("SELECT to_regclass('bot_runtime.candle_pattern_signals')").fetchone()[0]:
        return
    db.execute("UPDATE notification_queue SET status='cancelled' WHERE status='pending' AND id LIKE 'candle-patterns:%'")
