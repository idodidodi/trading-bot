"""Brain export with durable approvals. Unscored candidates stay upstream until expiration."""
from collections import defaultdict
import json
from brain.delivery import connect, release
import time

import psycopg
from brain.entry_scores import decisions

TTL = 600_000


def approved(db, feed, side, parents, minimum):
    if not (1 <= len(parents) <= 8 and side in ('bullish','bearish')):
        return False
    query = []
    for kind, p in parents:
        pin = kind == 'rsi-pb'
        frame = p.get('frame') or p.get('timeframe')
        if kind not in ('pin-bars','rsi','rsi-pb') or frame not in ('1h','4h'):
            return False
        query.append(dict(kind=kind, frame=frame, at=p['pin_at' if pin else 'parent_at'],
                          price=p['close' if pin else 'reference']))
    scores = decisions(db,dict(feed=feed, direction=side, parents=query))
    return scores if len(scores)==len(query) and all(r['score']>=minimum for r in scores) else []


def direct(db, minimum, now):
    from main_demo_followups import export
    candidates = export(db)
    if len(candidates)>=128:
        raise ValueError('Incomplete direct feed')
    for row in candidates:
        if not 0 <= now-row['occurredAt'] <= TTL:
            continue
        parents = [(p['kind'],p['payload']) for p in row['parents']]
        if scores := approved(db,'kraken:Kraken:'+row['source'],row['direction'],parents,minimum):
            yield dict(row,_scores=scores)


def grouped(db, minimum, now, since):
    rows = db.execute("""SELECT t.id,t.kind,t.source,t.direction,t.payload,t.chat,t.cursor_at,t.event,n.text,
        (SELECT jsonb_agg(a.details::jsonb) FROM activity_log a WHERE a.event='telegram-delivered'
         AND a.details::jsonb->>'event_id'='notification:'||t.event AND a.details::jsonb->>'chat_id'=t.chat)
        FROM alert_followup_tracks t JOIN alert_followup_routes r ON r.kind=t.kind AND r.chat=t.chat AND r.enabled
        LEFT JOIN notification_queue n ON n.id=t.event
        WHERE t.status='triggered' AND t.cursor_at BETWEEN %s AND %s
          AND t.payload#>>'{asset,provider}'='kraken'
        ORDER BY t.cursor_at,t.id LIMIT 2000""",(max(since,now-TTL),now)).fetchall()
    if len(rows)>=2000:
        raise ValueError('Incomplete group feed')
    groups = defaultdict(list)
    for row in rows:
        groups[row[7]].append(row)
    for event, group in groups.items():
        if not event or not all(r[9] for r in group):
            continue
        first=group[0]
        parents=[(r[1],r[4]) for r in group]
        if scores := approved(db,first[2],first[3],parents,minimum):
            for row in group:
                yield dict(zip(('trackId','kind','source','direction','parent','chat','occurredAt','id','text','deliveries'),row),_scores=scores)


def volume(db, minimum):
    rows=db.execute("""WITH recent AS MATERIALIZED (
 SELECT details FROM activity_log WHERE event='telegram-delivered'
 AND occurred>extract(epoch from now())-660), valid AS (
 SELECT id,payload FROM strk_volume_signals
 WHERE status='sent' AND created_at>now()-interval '11 minutes'
 AND (payload->>'expires_at')::bigint>extract(epoch from clock_timestamp()))
 SELECT v.id,v.payload,logs.d->>'chat_id',logs.d->>'message_id',logs.d->>'event_id'
 FROM valid v JOIN (SELECT details::jsonb d FROM recent) logs
 ON logs.d->>'event_id'=v.id AND logs.d->>'chat_id'='-5420465324'
 JOIN telegram_delivery j ON j.id=logs.d->>'delivery_id'
 AND j.accepted=1 AND j.outcome='sent' AND j.message_id::text=logs.d->>'message_id'
 LIMIT 2""").fetchall()
    if len(rows)>1:
        raise ValueError('Ambiguous volume feed')
    for row in rows:
        scores=decisions(db,dict(id=row[0],strategy='strk-volume-v1'))
        if len(scores)==1 and scores[0]['score']>=minimum:
            yield dict(zip(('id','payload','chat','message','event'),row),_scores=scores)


def run(channel, minimum, since=0):
    if type(minimum) is not int or not 1<=minimum<=10:
        raise ValueError('Missing minimum score')
    with psycopg.connect('dbname=trading_runtime',options='-c search_path=bot_runtime,pg_catalog -c default_transaction_read_only=on -c statement_timeout=5000') as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        now=int(time.time()*1000)
        if channel=='direct':
            rows = list(direct(db,minimum,now))
        elif channel=='group':
            rows = list(grouped(db,minimum,now,since))
        elif channel=='volume':
            rows = list(volume(db,minimum))
        else:
            raise ValueError('Unknown feed')
    if not rows:
        return []
    with connect() as ledger:
        return release(ledger,channel,rows,minimum)
