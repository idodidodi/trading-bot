"""Daily UTC Telegram summary using only the scanner's completed candles."""
from datetime import datetime, timezone
from html import escape
import json

from managed_assets import for_timeframe
from market_calendar import forex_market_open

DAY = 86400
START = 10 * 60
END = 60 * 60


def targets(config, midnight):
    day = datetime.fromtimestamp(midnight, timezone.utc)
    fx_open = forex_market_open(midnight * 1000) and (day.month, day.day) not in ((1, 1), (12, 25))
    for asset in config['assets']:
        market = asset.get('market')
        if not asset.get('enabled', True) or market not in ('forex', 'crypto'):
            continue
        if market == 'forex' and not fx_open:
            continue
        feed = for_timeframe(asset, 'daily')
        key = f"{feed['provider']}:{feed.get('exchange') or 'configured'}:{feed.get('symbol') or feed['id']}"
        yield market, asset['id'], key, feed


def summary(db, config, midnight):
    import scanner
    import pin_bars
    import rsi_pb
    from platform_app import load_rules

    cutoff = midnight * 1000
    rsi = load_rules()
    pin = pin_bars.load_rules()
    combined = rsi_pb.load_rules(rsi)
    minimum = max(scanner.minimum_history(rsi), pin_bars.minimum_history(pin),
                  rsi_pb.minimum_history(combined))
    day = datetime.fromtimestamp(midnight, timezone.utc)
    lines = [f'📊 <b>Daily · {day:%d %b %Y} · 00:10 UTC</b>']
    groups = {}
    for market, symbol, feed, asset in sorted(targets(config, midnight), key=lambda item: item[:2]):
        group = groups.setdefault(market, {'RSI divergence': {}, 'Pin Bars': {}, 'RSI + PB': {}, 'missing': [], 'evaluated': 0})
        rows = db.execute('''SELECT start,"end",open,high,low,close FROM candle_cache
            WHERE feed=%s AND asset=%s AND timeframe='daily' AND "end"<=%s
            ORDER BY start DESC LIMIT 300''', (feed, symbol, cutoff)).fetchall()
        try:
            bars = scanner.check_candles([scanner.Candle(*row) for row in rows], cutoff)
        except (TypeError, ValueError):
            bars = []
        if (not bars or bars[-1].end != cutoff or
                len(bars) < minimum):
            group['missing'].append(escape(symbol))
            continue
        group['evaluated'] += 1
        for label, signals in (
            ('RSI divergence', scanner.detect(bars, rsi, feed, 'daily', provisional=True)),
            ('Pin Bars', pin_bars.detect(bars, pin, feed, symbol, 'daily')),
            ('RSI + PB', rsi_pb.detect(bars, combined, feed, symbol, 'daily', asset)),
        ):
            for signal in signals:
                if signal['confirmed_at'] == cutoff:
                    group[label].setdefault(signal['direction'], set()).add(escape(symbol))
    for market, group in groups.items():
        missing = group.pop('missing')
        evaluated = group.pop('evaluated')
        if not evaluated and market == 'forex':
            continue
        lines.append(f'\n<b>{market.title()}</b> · {evaluated} checked')
        if not evaluated:
            lines.append('⚠️ Daily data unavailable — ' + ', '.join(missing))
            continue
        for label, directions in group.items():
            parts = []
            for direction, icon in (('bullish', '🟢'), ('bearish', '🔴')):
                names = sorted(directions.get(direction, ()))
                parts.append(f'{icon} {direction.title()} ({len(names)})' +
                             ('  ' + ', '.join(names) if names else ''))
            lines.extend([label, ' · '.join(parts)])
        if missing:
            lines.append('⚠️ Daily data unavailable — ' + ', '.join(missing))
    return '\n'.join(lines) if len(lines) > 1 else ''


class DailyReport:
    def __init__(self):
        self.next_attempt = 0

    def poll(self, store, now):
        import report_digest
        import report_channels
        midnight = int(now // DAY) * DAY
        if now < self.next_attempt or not START <= now - midnight < END:
            return
        self.next_attempt = now + 90
        if not report_digest.active() or not report_digest.allowed(store):
            return
        with store.connect() as db:
            row = db.execute('SELECT payload FROM managed_config WHERE id=1').fetchone()
            if not row:
                return
            config = json.loads(row[0])
            if not config.get('stock_reports', {}).get('enabled'):
                return
            body = summary(db, config, midnight)
        if body and report_digest.allowed(store):
            report_channels.telegram(store, f'daily-markets-{midnight}', body)
            self.next_attempt = midnight + DAY
