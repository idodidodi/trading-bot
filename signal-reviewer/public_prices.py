"""Optional isolated reader of public trade OHLC. No account or database access."""
import json
import math
import os
from pathlib import Path
import time
import urllib.request
from urllib.error import HTTPError

# Match the scanner's exact provider identifiers. Never substitute spot for futures.
CONTRACTS = ("PF_NEARUSD", "PF_STRKUSD")
PAIRS = ("XRP/USD", "DOGE/USD", "PAXG/USD")
DAY = 86400000


def prices(url):
    with urllib.request.urlopen(url, timeout=8) as response:
        return json.load(response)


def bar(start, duration, values):
    if type(start) is not int or start <= 0 or start % duration:
        raise ValueError("Bad candle time")
    o, h, l, c = map(float, values)
    if not all(math.isfinite(p) and p > 0 for p in (o, h, l, c)) or h < max(o, c) or l > min(o, c):
        raise ValueError("Bad price")
    return [start, start + duration, o, h, l, c]


def fetch(symbol, minutes, until):
    duration = minutes * 60000
    if symbol in CONTRACTS:
        data = prices(f"https://futures.kraken.com/api/charts/v1/trade/{symbol}/{minutes}m"
                      f"?count=2500&to={until // 1000}")
        rows = [bar(row["time"], duration, [row[k] for k in ("open", "high", "low", "close")])
                for row in data["candles"]]
    elif symbol in PAIRS:
        pair = symbol.replace("/", "")
        data = prices(f"https://api.kraken.com/0/public/OHLC?pair={pair}&interval={minutes}&assetVersion=1")
        if data["error"] or set(data["result"]) != {symbol, "last"}:
            raise ValueError("Unexpected spot response")
        # Kraken's last spot candle is always provisional.
        rows = [bar(row[0] * 1000, duration, row[1:5]) for row in data["result"][symbol][:-1]]
    else:
        raise ValueError("Unsupported symbol")
    return [row for row in rows if row[1] <= until]


def update(cache, now):
    for symbol in CONTRACTS + PAIRS:
        feed = "kraken:Kraken:" + symbol
        # Futures supports pagination. Spot has only the most recent 720 bars.
        for minutes in ((1,) if symbol in CONTRACTS else (1, 5, 15)):
            frame = f"{minutes}m"
            existing = cache.setdefault(feed, {}).get(frame, [])
            bars = {b[0]: b for b in existing if now - 8 * DAY <= b[0] and b[1] <= now}
            until = now
            for _ in range(5 if symbol in CONTRACTS else 1):
                try:
                    time.sleep(1.2)
                    page = fetch(symbol, minutes, until)
                except HTTPError as exc:
                    exc.close()
                    if exc.code == 429:
                        return
                    break
                except (ValueError, KeyError, TypeError, OSError, IndexError):
                    break
                if not page:
                    break
                oldest = min(row[0] for row in page)
                overlap = oldest in bars
                bars.update((b[0], b) for b in page if b[0] >= now - 8 * DAY)
                if overlap or oldest <= now - 7 * DAY or oldest >= until:
                    break
                until = oldest
            cache[feed][frame] = sorted(bars.values())


def read_cache(path):
    try:
        return json.loads(path.read_bytes())
    except (OSError, ValueError):
        return {}


if __name__ == "__main__":
    directory = Path(os.environ["XDG_RUNTIME_DIR"]) / "signal-reviewer"
    directory.mkdir(mode=0o700, exist_ok=True)
    path = directory / "prices.json"
    cache = read_cache(path)
    update(cache, int(time.time() * 1000))
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(cache, allow_nan=False, separators=(",", ":")))
    os.replace(temp, path)
