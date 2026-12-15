"""Long-only STRK volume momentum alerts. No account or execution access."""
import json
import math
import statistics
import time
import urllib.request
from datetime import datetime, timezone

STRATEGY = 'strk-volume-v1'
SOURCE = 'PF_STRKUSD'
CHAT = '-5420465324'
HISTORY = 400
CHECKS = (600, 900)
WINDOW = 60


def event_id(hour):
    return f'{STRATEGY}:{hour}'


def history(checkpoint):
    # Ask explicitly for the most recent completed 5m candle. Never use a
    # future observation or silently replace a missing interval with zero.
    url = (f'https://futures.kraken.com/api/charts/v1/trade/{SOURCE}/5m'
           f'?count=5000&to={checkpoint - 300}')
    with urllib.request.urlopen(url, timeout=12) as response:
        return json.load(response)['candles']


def evaluate(rows, checkpoint):
    """Use the first 10 or 15 minutes of each hour for volume comparisons."""
    offset = checkpoint % 3600
    if offset not in CHECKS:
        raise ValueError('Invalid checkpoint')
    hour = checkpoint - offset
    first = hour - HISTORY * 3600
    width = offset // 300
    bars = []
    for row in rows:
        stamp = row['time']
        if type(stamp) is not int or stamp % 300000:
            raise ValueError('Invalid Kraken 5m timestamp')
        if stamp < first * 1000:
            continue
        if stamp != (first + len(bars) * 300) * 1000 or stamp >= checkpoint * 1000:
            raise ValueError('Gap, duplicate or unclosed Kraken candle')
        bar = tuple(float(row[key]) for key in ('open', 'high', 'low', 'close', 'volume'))
        o, h, lo, c, vol = bar
        if not all(map(math.isfinite, bar)) or vol < 0 or not (
                0 < lo <= min(o, c) <= max(o, c) <= h):
            raise ValueError('Invalid Kraken OHLCV')
        bars.append(bar)
    if len(bars) != HISTORY * 12 + width:
        raise ValueError('Incomplete Kraken 5m history')

    past = [bars[i:i+12] for i in range(0, HISTORY * 12, 12)]
    current = bars[-width:]
    closes = [block[-1][3] for block in past]
    ema = [closes[0]]
    for close in closes[1:]:
        ema.append(ema[-1] + 2 / 21 * (close - ema[-1]))
    ranges = []
    for block, prev in zip(past[-14:], closes[-15:-1]):
        ranges.append(max(prev, max(b[1] for b in block)) -
                      min(prev, min(b[2] for b in block)))
    atr = statistics.mean(ranges)
    price = current[-1][3]
    high, low = max(b[1] for b in current), min(b[2] for b in current)
    if not (atr > 0 and closes[-1] > ema[-1] > ema[-4]
            and price - current[0][0] >= .4 * atr - 1e-12
            and high - price <= .2 * (high - low) + 1e-12):
        return None

    def volume(block):
        return sum(b[4] for b in block)

    reference = [volume(block[:width]) for block in past[-100:]]
    avg = statistics.mean(reference[-20:])
    total, prior = volume(current), volume(current[:-1])
    percentile = sum(v <= total for v in reference)
    if min(prior, statistics.median(reference[-20:])) <= 0:
        return None
    acceleration = current[-1][4] * (width - 1) / prior
    if total < 5 * avg or percentile < 90 or acceleration < 1.5:
        return None
    return dict(strategy=STRATEGY, source=SOURCE, side='long', timeframe='1h',
                hour_start=hour, hour_end=hour+3600, checkpoint=checkpoint,
                expires_at=checkpoint+300, price=price, atr14=atr,
                risk_fraction=.5*atr/price, volume=total, volume_avg_20=avg,
                volume_source='kraken:futures:trade', volume_type='provider',
                rvol=total/avg, percentile_100=percentile, acceleration=acceleration)


def message(signal):
    at = datetime.fromtimestamp(signal['checkpoint'], timezone.utc)
    return (f"TEST · STRK/USD perpetual · LONG · 1h +{at.minute}m\n"
            f"Kraken {SOURCE} · {at:%Y-%m-%d %H:%M} UTC\n"
            f"Price {signal['price']:.8g} USD · volume {signal['volume']:,.0f}\n"
            f"RVOL {signal['rvol']:.2f}× · acceleration {signal['acceleration']:.2f}×\n"
            f"Initial risk {signal['risk_fraction']:.3%} · trail 0.5R from +1.25R\n"
            f"Exit at hour end · Demo signal only")


def eligible(store):
    with store.connect() as db:
        row = db.execute('SELECT payload FROM managed_config WHERE id=1').fetchone()
    return bool(row and any(
        a.get('provider') == 'kraken' and a.get('symbol') == SOURCE
        and a.get('enabled') is True and '1h' in a.get('timeframes', [])
        for a in json.loads(row[0])['assets']))


def reconcile(store, key, token):
    # The ledger and Telegram acknowledgement commit together. Never repeat
    # a send with an uncertain outcome, even after restart.
    from telegram_delivery import digest
    delivery_id = digest(token.split(':', 1)[0] + '\0' + CHAT) + ':' + digest(key)
    with store.connect() as db:
        db.execute("""UPDATE strk_volume_signals SET status='sent'
            WHERE id=%s AND status='sending' AND EXISTS (
              SELECT 1 FROM telegram_delivery WHERE id=%s AND accepted=1
              AND outcome='sent' AND message_id > 0)""", (key, delivery_id))


def publish(store, token, dry_run, signal, send):
    from telegram_delivery import deliver
    from local_settings import delivery_dry_run
    key = event_id(signal['hour_start'])
    dry = delivery_dry_run(store, dry_run)
    with store.connect() as db:
        won = db.execute("""INSERT INTO strk_volume_signals(id,payload,status)
          VALUES (%s,%s::jsonb,%s) ON CONFLICT DO NOTHING RETURNING id""",
          (key, json.dumps(signal, allow_nan=False), 'dry-run' if dry else 'sending')).fetchone()
    if not won or dry:
        return
    if not token or not eligible(store) or time.time() >= signal['checkpoint'] + WINDOW:
        with store.connect() as db:
            db.execute("UPDATE strk_volume_signals SET status='skipped' WHERE id=%s", (key,))
        return
    def guarded_send(*args, **kwargs):
        if time.time() >= signal['checkpoint'] + WINDOW or delivery_dry_run(store, dry_run):
            raise RuntimeError('STRK delivery window closed')
        return send(*args, **kwargs)

    deliver(store, token, CHAT, message(signal), key, guarded_send)
    reconcile(store, key, token)


def scan(store, token, dry_run, checkpoint, send):
    key = event_id(checkpoint - checkpoint % 3600)
    with store.connect() as db:
        existing = db.execute('SELECT status FROM strk_volume_signals WHERE id=%s', (key,)).fetchone()
    if existing:
        if existing[0] == 'sending':
            reconcile(store, key, token)
        return
    if not eligible(store):
        return
    signal = evaluate(history(checkpoint), checkpoint)
    if signal and checkpoint <= time.time() < checkpoint + WINDOW:
        publish(store, token, dry_run, signal, send)
    store.log('STRK volume checkpoint', json.dumps(dict(checkpoint=checkpoint, qualified=bool(signal))))


def worker(store, token, dry_run, send, stop):
    from postgres_store import WorkerOwned
    completed = None
    while not stop.is_set():
        now = time.time()
        hour = int(now // 3600) * 3600
        checkpoint = next(hour + offset for offset in (*CHECKS, 3600 + CHECKS[0])
                          if hour + offset + WINDOW > now and hour + offset != completed)
        if now < checkpoint + 4:
            stop.wait(checkpoint + 4 - now)
            continue
        try:
            scan(store, token, dry_run, checkpoint, send)
            completed = checkpoint
        except WorkerOwned:
            raise
        except Exception as exc:
            store.log('STRK volume check failed', type(exc).__name__)
            stop.wait(8)
