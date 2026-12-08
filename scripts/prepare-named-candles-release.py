"""Prepare, never publish, an additive release against a production source snapshot.

Reject unknown scanner layouts. The manifest pins input and output hashes so a
subsequent deployment can refuse source drift instead of replacing newer code.
"""
import argparse
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def replace_once(text, old, new):
    if text.count(old) != 1:
        raise ValueError('Production source changed; review the integration anchor: ' + old[:80])
    return text.replace(old, new, 1)


def build(source, output):
    output.mkdir(parents=True, exist_ok=True)
    manifest = dict(status='prepared-not-deployed', inputs={}, outputs={})
    sources = {name:(source/name).read_text() for name in ('scanner.py','telegram_routing.py','platform_app.py')}
    for name,text in sources.items():
        manifest['inputs'][name] = hashlib.sha256(text.encode()).hexdigest()
    scanner = sources['scanner.py']
    scanner = replace_once(scanner, '    import ma_cross\n', '    import ma_cross\n    import named_candles\n    named_rules = named_candles.load_rules()\n')
    scanner = replace_once(scanner, '        for timeframe in scan_frames:\n',
        "        named_enabled = named_candles.enabled(configured_asset)\n"
        "        if named_enabled:\n"
        "            scan_frames = ['daily', '4h', '1h'] + [f for f in scan_frames if f not in ('daily', '4h', '1h')]\n"
        '        for timeframe in scan_frames:\n')
    scanner = replace_once(scanner, "            asset=asset | {'_resume':resumes}\n",
        "            asset=asset | {'_resume':resumes}\n"
        "            if named_enabled and timeframe in ('daily', '4h', '1h'):\n"
        "                strategies.append('named-context' if timeframe == 'daily' else 'named-candles')\n")
    scanner = replace_once(scanner, " + cross_rules['version']))", " + cross_rules['version'] + (named_rules['version'] + str(config_revision) if named_enabled else '')))")
    scanner = replace_once(scanner, "else row['ma_cross']\n", "else row['ma_cross'] if 'ma-cross' in strategies else dict(status='context cached')\n")
    # Use exactly the same isolated new-engine call as the locally tested scanner.
    local = (ROOT/'scanner.py').read_text()
    start = local.index("                if 'named-candles' in strategies:\n")
    end = local.index('\n            except ', start) + 1
    scanner = replace_once(scanner, '            except MarketClosed as exc:\n', local[start:end] + '            except MarketClosed as exc:\n')
    sources['scanner.py'] = scanner
    signature = 'def deliver_routed(store, token, general, text, event, send, silent=False, payload=None, notification_key=None):\n'
    local = (ROOT/'telegram_routing.py').read_text()
    start = local.index(signature)+len(signature)
    end = start + 237
    sources['telegram_routing.py'] = replace_once(sources['telegram_routing.py'],signature,signature+local[start:end])
    sources['platform_app.py'] = replace_once(sources['platform_app.py'], "'trend-pin-bars:'))", "'trend-pin-bars:', 'named-candles:'))")
    for name in ('named_candles.py','named_candle_context.py','cloud/named-candles.sql'):
        sources[name] = (ROOT/name).read_text()
    for name,text in sources.items():
        if name.endswith('.py'):
            compile(text,name,'exec')
        destination = output/name
        destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_text(text)
        manifest['outputs'][name] = hashlib.sha256(text.encode()).hexdigest()
    (output/'manifest.json').write_text(json.dumps(manifest,indent=2)+'\n')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True)
    args = parser.parse_args()
    manifest = build(args.source,args.output)
    print(f'Prepared {len(manifest["outputs"])} files; no production writes or service changes.')
