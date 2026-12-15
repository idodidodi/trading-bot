"""Isolated historical price reader. Only GET requests and local export reads."""
from collections import defaultdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import re
import time
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from minute_windows import MINUTE, valid
from public_prices import DAY, PAIRS, read_cache

SETTINGS = {"ALPACA_API_KEY", "ALPACA_SECRET_KEY", "TIINGO_API_KEY",
            "COLMEX_FILES_DIR", "COLMEX_TIME_POLICY"}
SIP = {"Alpaca-sip-split", "Alpaca-sip-split-rth-open-v1",
       "Alpaca-sip-portfolio-extended-2026-12-08-v1"}


def settings(path):
    values = {}
    for line in path.read_text().splitlines():
        name, _, value = line.partition("=")
        if name in SETTINGS:
            values[name] = value.strip().strip("'\"")
    return values


def get(url, params, headers=None):
    request = Request(url + "?" + urlencode(params), headers=headers or {}, method="GET")
    with urlopen(request, timeout=20) as response:
        return json.load(response)


def stamp(t):
    dt = datetime.fromisoformat(t.replace("Z", "+00:00"))
    if not dt.tzinfo:
        raise ValueError("Missing timezone")
    return int(dt.timestamp() * 1000)


def utc(t):
    return datetime.fromtimestamp(t / 1000, timezone.utc).isoformat()


def alpaca(symbols, start, end, config):
    params = dict(symbols=",".join(sorted(symbols)), timeframe="1Min", feed="sip",
                  adjustment="split", asof="-", sort="asc", limit=10000,
                  start=utc(start), end=utc(end-1000))
    headers = {"APCA-API-KEY-ID": config["ALPACA_API_KEY"],
               "APCA-API-SECRET-KEY": config["ALPACA_SECRET_KEY"]}
    for _ in range(16):
        data = get("https://data.alpaca.markets/v2/stocks/bars", params, headers)
        for symbol, rows in data["bars"].items():
            if symbol not in symbols:
                raise ValueError("Wrong instrument")
            for row in rows:
                yield symbol, stamp(row["t"]), [row[k] for k in "ohlc"]
        if not data.get("next_page_token"):
            return
        params["page_token"] = data["next_page_token"]
        time.sleep(0.7)
    raise ValueError("Incomplete stock pagination")


def gold(start, end, config):
    data = get("https://api.tiingo.com/tiingo/fx/xauusd/prices",
               dict(startDate=utc(start)[:10], endDate=utc(end)[:10], resampleFreq="1min"),
               {"Authorization": "Token " + config["TIINGO_API_KEY"], "Accept": "application/json"})
    for row in data:
        if row["ticker"] != "xauusd":
            raise ValueError("Wrong FX pair")
        yield "XAU/USD", stamp(row["date"]), [row[k] for k in ("open", "high", "low", "close")]


def colmex(symbol, config):
    from colmex_mt4 import reader
    data = reader.snapshot(config["COLMEX_FILES_DIR"], symbol)
    policy = reader.read_json(config["COLMEX_TIME_POLICY"], 65536)
    for t, o, h, l, c, *_ in reader.utc_rows(data, policy):
        yield symbol, t * 1000, [o, h, l, c]


def spot(symbol, start, end):
    # Older spot OHLC cannot be paged. Require trades beyond the interval to
    # prove pagination finished, and never synthesize a trade-free minute.
    cursor = start * 1000000
    bars = {}
    for _ in range(8):
        time.sleep(1.5)
        data = get("https://api.kraken.com/0/public/Trades",
                   dict(pair=symbol.replace("/", ""), since=cursor, assetVersion=1))
        if data["error"] or set(data["result"]) != {symbol, "last"}:
            raise ValueError("Wrong spot pair or API error")
        for price, _, ts, *_ in data["result"][symbol]:
            t = int(ts // 60) * MINUTE
            if t >= end:
                return [(symbol, k, v) for k, v in sorted(bars.items())]
            if t >= start:
                p = float(price)
                b = bars.setdefault(t, [p, p, p, p])
                b[1], b[2], b[3] = max(b[1], p), min(b[2], p), p
        cursor = data["result"]["last"]
    raise ValueError("Incomplete spot pagination")


def batches(wanted, config):
    stocks = {}
    for feed, spans in wanted.items():
        provider, venue, symbol = feed.split(":", 2)
        if provider == "alpaca" and venue in SIP and re.fullmatch(r"[A-Z0-9.-]{1,16}", symbol):
            stocks[feed] = spans
        elif feed == "tiingo:Tiingo-UTC:XAU/USD":
            yield {feed: spans}, gold(min(a for a,b in spans), max(b for a,b in spans), config)
        elif provider == "colmex" and venue == "Colmex-MT4":
            yield {feed: spans}, colmex(symbol, config)
        elif provider == "kraken" and venue == "Kraken" and symbol in PAIRS:
            for a,b in sorted(spans):
                if b-a <= 3600000:
                    yield {feed: [(a,b)]}, spot_rows(symbol, a, b)
    if stocks:
        spans = [span for group in stocks.values() for span in group]
        yield stocks, alpaca({f.split(":")[2] for f in stocks},
                             min(a for a,b in spans), max(b for a,b in spans), config)


def spot_rows(symbol, start, end):
    yield from spot(symbol, start, end)


def update(requests, cache, config, now):
    wanted = {}
    for feed, spans in requests.items():
        pending = []
        for a,b in spans:
            if not now - 8*DAY <= a < b <= now or (b-a) % MINUTE:
                continue
            prior = cache.get(feed, {}).get(f"{a}-{b}", {})
            if prior.get("retry", 0) <= now:
                pending.append((a,b))
        if pending:
            wanted[feed] = pending
    for batch, source in batches(wanted, config):
        by_symbol = defaultdict(dict)
        try:
            for symbol, t, values in source:
                row = [t, t + MINUTE, *map(float, values)]
                if t % MINUTE or not valid(row) or t in by_symbol[symbol]:
                    raise ValueError("Invalid or duplicate minute")
                by_symbol[symbol][t] = row
        except (ValueError, KeyError, IndexError, ImportError, TypeError, OSError) as exc:
            # Never log provider responses, URLs or credentials.
            print("Minute history unavailable", next(iter(batch)).split(":")[0], type(exc).__name__)
            continue
        for feed, spans in batch.items():
            bars = by_symbol[feed.split(":")[2]]
            for a,b in spans:
                rows = [bars[t] for t in range(a,b,MINUTE) if t in bars]
                complete = len(rows) * MINUTE == b-a
                cache.setdefault(feed, {})[f"{a}-{b}"] = dict(
                    end=b, retry=now + (DAY if complete else 3600000),
                    rows=rows if complete else [])
    return {feed: {k:v for k,v in entries.items() if v["end"] >= now-8*DAY}
            for feed, entries in cache.items()}


if __name__ == "__main__":
    directory = Path(os.environ["XDG_RUNTIME_DIR"]) / "signal-reviewer"
    path = directory / "minutes.json"
    config = settings(Path.home()/".config/FamilyTradingBotPostgres/worker.env")
    requests = read_cache(directory / "windows.json")
    cache = update(requests, read_cache(path), config, int(time.time()*1000))
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(cache, allow_nan=False, separators=(",", ":")))
    os.replace(tmp, path)
