"""Prepare the explicit NEAR feed change; no automatic production mutation."""
import copy


def configure(config):
    from managed_assets import validate_asset
    result = copy.deepcopy(config)
    matches = [a for a in result['assets'] if a['id'] == 'NEARUSD']
    if len(matches) != 1:
        raise ValueError('Expected exactly one NEARUSD asset')
    asset = matches[0]
    if asset.get('symbol') not in ('NEAR/USD','PF_NEARUSD'):
        raise ValueError('Unexpected NEAR source; inspect before switching')
    asset.update(provider='kraken',exchange='Kraken',symbol='PF_NEARUSD',
                 market='crypto',feed_confirmed=True,timeframe_providers={},tradingview_symbol='KRAKEN:NEARUSD.PM')
    validate_asset(asset)
    return result


def apply(db, expected_revision):
    """Run in one transaction with the existing scanner stopped, after approval."""
    import json
    import time
    from rsi_pb import cancel_changed
    db.execute('SELECT pg_advisory_xact_lock(714269001)')
    row = db.execute('SELECT revision,payload FROM managed_config WHERE id=1 FOR UPDATE').fetchone()
    if not row or row[0] != expected_revision:
        raise ValueError('Configuration revision changed; review the current NEAR asset first')
    previous = json.loads(row[1])
    updated = configure(previous)
    if previous == updated:
        return dict(revision=row[0],changed=False)
    cancel_changed(db,previous['assets'],updated)
    target = 'kraken:Kraken:PF_NEARUSD'
    # Preserve historical findings/receipts but stop queued old-feed notifications.
    signals = db.execute("""UPDATE signals SET status='cancelled',error=NULL
        WHERE status='pending' AND payload::jsonb->>'asset'='NEARUSD'
        AND payload::jsonb->>'symbol'<>%s""",(target,)).rowcount
    notes = 0
    for prefix, table in [('pin-bars','pin_bar_signals'),('bb-pin-bars','bb_pin_bar_signals'),
                          ('trend-pin-bars','trend_pin_bar_signals'),('ma-cross','ma_cross_signals'),
                          ('rsi-pb','rsi_pb_signals')]:
        if not db.execute('SELECT to_regclass(%s)',('bot_runtime.'+table,)).fetchone()[0]:
            continue
        notes += db.execute(f"""UPDATE notification_queue q SET status='cancelled'
            FROM {table} s WHERE q.status='pending' AND q.id=%s||s.id
            AND coalesce(s.payload::jsonb->>'asset',s.payload::jsonb->>'symbol')='NEARUSD'
            AND s.payload::jsonb->>'source'<>%s""",(prefix+':',target)).rowcount
    payload = json.dumps(updated)
    revision = row[0]+1
    db.execute('UPDATE managed_config SET revision=%s,payload=%s WHERE id=1',(revision,payload))
    db.execute('INSERT INTO config_history VALUES(%s,%s,%s)',(revision,payload,time.time()))
    return dict(revision=revision,changed=True,cancelled_old_signals=signals,cancelled_old_notifications=notes)
