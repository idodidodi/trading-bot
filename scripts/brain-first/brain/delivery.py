"""Brain release records. A receipt is not an order or a fill."""
from collections import defaultdict
from psycopg.types.json import Jsonb
import psycopg

ROUTE = 'main-demo-followups-v1'
SOURCE = 'brain-numeric-v1'


def connect():
    return psycopg.connect('dbname=trading_runtime', options='-c search_path=brain_delivery,pg_catalog -c statement_timeout=3000')


def normalize(channel, rows):
    if channel == 'group':
        grouped = defaultdict(list)
        for r in rows:
            grouped[r['id']].append(r)
        for matches in grouped.values():
            first = matches[0]
            if any(any(r[k] != first[k] for k in ('source','direction','kind','chat','occurredAt')) for r in matches):
                raise ValueError('Inconsistent group')
            parents = [dict(trackId=r['trackId'], **r['parent']) for r in matches]
            yield matches, dict(first, parents=parents), first['occurredAt']+600000
        return
    for row in rows:
        if channel == 'volume':
            yield [row], row.copy(), row['payload']['expires_at']*1000
            continue
        symbol, side, t, kind = (row[k] for k in ('source','direction','occurredAt','kind'))
        key = f'{ROUTE}:{symbol}:{t}:{side}' + (':rsi-pb' if kind=='rsi-pb' else '')
        frames = list(dict.fromkeys(p['payload']['frame'] for p in row['parents']))
        yield [row], dict(id=key,route=ROUTE,kind=kind,strategy=row['strategy'],direction=side,
                          occurredAt=t,parents=row['parents'],parentFrames=frames,
                          parent=dict(asset=dict(symbol=symbol,provider='kraken',market='crypto'))), t+600000


def release(db, channel, rows, minimum):
    result = []
    for members, signal, expiry in normalize(channel, rows):
        scores = members[0]['_scores']
        signal.pop('_scores',None)
        for m in members:
            m.pop('_scores',None)
        values = (signal['id'],channel,Jsonb(signal),Jsonb(scores),minimum,expiry)
        db.execute("""INSERT INTO approvals(event_id,channel,signal,scores,minimum,expires_ms)
                   VALUES (%s,%s,%s,%s,%s,%s) ON CONFLICT(event_id) DO NOTHING""",values)
        row = db.execute("""SELECT id::text FROM approvals WHERE event_id=%s AND channel=%s
              AND signal=%s AND scores=%s AND minimum=%s AND expires_ms=%s AND consumed_at IS NULL
              AND expires_ms >= extract(epoch from clock_timestamp())*1000""",values).fetchone()
        if row:
            for m in members:
                result.append(dict(m,approval=dict(source=SOURCE,id=row[0])))
    return result


def receipt(db, ids):
    for key in set(ids):
        if not db.execute("""UPDATE approvals SET received_at=coalesce(received_at,clock_timestamp())
            WHERE id::text=%s AND consumed_at IS NULL RETURNING event_id""",(key,)).fetchone():
            raise ValueError('Unknown Brain receipt')


def verify(db, signal, minimum, consume=False):
    value = signal.copy()
    token = value.pop('approval',None)
    ref = str(value.get('id',''))[:250]
    reason = 'missing source'
    if isinstance(token,dict) and token.get('source')==SOURCE and isinstance(token.get('id'),str):
        row = db.execute("""SELECT scores,signal=%s,minimum,received_at IS NOT NULL,consumed_at IS NOT NULL,
               CASE WHEN channel='volume' THEN expires_ms>extract(epoch from clock_timestamp())*1000
               ELSE expires_ms>=extract(epoch from clock_timestamp())*1000 END
               FROM approvals WHERE id::text=%s AND event_id=%s FOR UPDATE""",
               (Jsonb(value),token['id'],ref)).fetchone()
        reason = 'unknown approval'
        if row:
            scores,match,threshold,received,used,fresh = row
            reason = ('signal mismatch' if not match else 'threshold changed' if threshold!=minimum else
                      'missing receipt' if not received else 'already used' if used else 'expired' if not fresh else '')
            if not reason and (not scores or current_scores(db,value)!=scores
                               or any(r['score']<minimum for r in scores)):
                reason = 'decision changed'
            if not reason:
                if consume:
                    db.execute('UPDATE approvals SET consumed_at=clock_timestamp() WHERE event_id=%s',(ref,))
                return dict(scores=scores,approval=token['id'])
    db.execute("INSERT INTO audit(action,reference,detail) VALUES ('rejected',%s,%s)",(ref,Jsonb(dict(reason=reason))))
    return dict(error=reason)


def observations(db, ids, received=False):
    if received:
        db.execute("""UPDATE observations SET received_at=clock_timestamp()
                   WHERE signal_id=ANY(%s::text[]) AND received_at IS NULL""",(ids,))
    else:
        db.execute("""INSERT INTO observations(signal_id) SELECT unnest(%s::text[])
                   ON CONFLICT DO NOTHING""",(ids,))


def current_scores(db, value):
    from brain.entry_scores import decisions
    if value.get('payload',{}).get('strategy')=='strk-volume-v1':
        return decisions(db,dict(id=value['id'],strategy='strk-volume-v1'))
    direct = value.get('route')==ROUTE
    feed = 'kraken:Kraken:'+value['parent']['asset']['symbol'] if direct else value['source']
    parents = []
    for item in value['parents']:
        kind = item['kind'] if direct else value['kind']
        p = item['payload'] if direct else item
        pin = kind=='rsi-pb'
        parents.append(dict(kind=kind,frame=p['frame' if direct else 'timeframe'],
                            at=p['pin_at' if pin else 'parent_at'],price=p['close' if pin else 'reference']))
    return decisions(db,dict(feed=feed,direction=value['direction'],parents=parents))
