"""Display identities only. Bind in the same transaction as the canonical event."""
import hashlib
import json
import re


def frame(value):
    value = value.lower()
    return {'daily':'1D', 'weekly':'1W', 'monthly':'1MO', '1mo':'1MO'}.get(value, value.upper())


def bind(db, canonical, market, timeframe, references=(), parents=()):
    from telegram_routing import market_group
    category = {'crypto':'C', 'forex':'F', 'stocks':'S'}.get(market_group(market), 'O')
    prefix = category + '-' + frame(timeframe)
    # Never mutate an existing mapping. Sequence gaps after rollback/races are intentional.
    db.execute("""INSERT INTO bot_runtime.signal_aliases(canonical,prefix,parents)
        SELECT %s,%s,%s::text[] WHERE NOT EXISTS
        (SELECT FROM bot_runtime.signal_aliases WHERE canonical=%s)
        ON CONFLICT DO NOTHING""", (canonical,prefix,list(dict.fromkeys(filter(None,parents))),canonical))
    db.execute("""INSERT INTO bot_runtime.signal_alias_keys(reference,canonical)
        SELECT DISTINCT ref,%s FROM unnest(%s::text[]) AS refs(ref)
        ORDER BY ref ON CONFLICT DO NOTHING""", (canonical,[canonical,*filter(None,references)]))


def link(db, key, parent):
    db.execute("""INSERT INTO bot_runtime.signal_alias_keys(reference,canonical)
            SELECT %s,canonical FROM bot_runtime.signal_alias_keys WHERE reference=%s
            ON CONFLICT DO NOTHING""",(key,parent))


def lookup(db, key):
    row = db.execute('SELECT alias,parents FROM bot_runtime.signal_alias_lookup WHERE reference=%s',
                     (key,)).fetchone()
    return dict(signal_alias=row[0],parent_aliases=row[1]) if row else {}


def canonical_event(db, event, signal, route):
    if event['origin'] != 'live' or event['kind'] != 'detected' or event['strategy']=='chase-4h-5m':
        return
    from telegram_routing import recover
    market = event['instrument']['market']
    if market in (None,'','unknown'):
        market = recover(db, signal)
    bind(db,event['signal_id'],market,event['timeframe'],[route])


def group(db, key, tracks, at):
    # Group delivery IDs contain a chat. The occurrence identity must not.
    first = tracks[0]
    ordered = sorted(tracks,key=lambda t:(t['payload']['parent_at'], t['id']),reverse=True)
    refs = [t['payload'].get('parent_event') or 'track:'+t['id'] for t in ordered]
    identity = [first['source'],first['kind'],first['direction'],at,sorted(refs)]
    cid = 'follow:'+hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    tf = '4h' if any(t['payload']['timeframe']=='4h' for t in tracks) else '1h'
    bind(db,cid,first['payload']['asset'].get('market'),tf,['notification:'+key],refs)


def direct(db, symbol, at, direction, matches, standalone=False):
    # Private demo watches have no Telegram parent event. Preserve their own
    # detection identity rather than guessing a scanner parent from a price.
    cid = f'main-demo-followups-v1:{symbol}:{at}:{direction}'
    frames = [m['payload']['frame'] for m in matches]
    refs = []
    if standalone:
        cid += ':rsi-pb'
    else:
        for m in matches:
            p = m['payload']
            key = f"watch:{symbol}:{m['kind']}:{direction}:{p['frame']}:{p['parent_at']}"
            bind(db,key,'crypto',p['frame'])
            refs.append(key)
    bind(db,cid,'crypto','4h' if '4h' in frames else frames[0],parents=refs)


def stock(db, cycle, events):
    for event in events:
        if event['kind']=='invalid':
            continue
        key = 'stock-rsi-watch:'+event['id']
        parent = [e for e in cycle['events'] if e['kind']=='higher' and e['setup_id']==event['setup_id']]
        refs = ['stock-rsi-watch:'+e['id'] for e in parent if e['id']!=event['id']]
        bind(db,key,'stock',event['higher'],parents=refs)


def chase(db, session, event, key):
    from platform_app import signal_alert_event
    from signal_contract import signal_event
    root = session['root']
    parent = signal_alert_event(root)
    if event['kind']=='started':
        link(db,key,parent)
    elif event['kind']=='chase':
        signal = event['signal'] | dict(version=session['version'])
        sid = signal_event('chase-4h-5m',signal)['signal_id']
        # The same child may occur under two different parent watches.
        # The score's child-only ID is unchanged, as are the user-specific delivery keys.
        cid = 'chase:'+hashlib.sha256(json.dumps([parent, sid]).encode()).hexdigest()
        from crypto_chase_policy import is_crypto
        bind(db,cid,'crypto' if is_crypto(root) else root.get('market'),
             root['timeframe'],[key],[parent])


def annotate(text, identity, limit):
    from telegram_formatting import utf16_length
    if not identity.get('signal_alias'):
        return text, None
    line = 'ID: '+identity['signal_alias']
    parents = identity.get('parent_aliases',[])
    if parents:
        line += '\nParent ID: '+', '.join(parents)
    lines = text.split('\n')
    for prefix in (None,'--------------------','Original alert: '):
        if prefix:
            lines = [s for s in lines if not s.startswith(prefix)]
        body = '\n'.join(lines+[line])
        if utf16_length(body)<=limit:
            return body,None
    # Even a completely full caption retains its essential content. Put
    # the ID on a copy button, with no callback or second Telegram message.
    return text, identity['signal_alias']


def copy_row(alias):
    return [[dict(text='ID: '+alias, copy_text=dict(text=alias))]] if alias else []


def collapsed(original, label, badge=None):
    text = original.get('caption',original.get('text',''))
    lines = re.findall(r'^(?:Parent )?ID: [CSFO]-[A-Z0-9]+-[0-9]{6,}(?:, [CSFO]-[A-Z0-9]+-[0-9]{6,})*$',text,re.M)
    if badge:
        lines.append('ID: '+badge)
    return '\n'.join([label,*lines])
