"""Read-only Brain reporting export. No execution API, trading cursor or credentials in output."""
import argparse
import json

RECEIPTS = """
WITH receipts AS (
 SELECT id, (occurred*1000)::bigint AS reported, details::jsonb AS doc
 FROM bot_runtime.activity_log WHERE event='telegram-delivered'
), accepted AS (
 SELECT r.id, r.reported, r.doc->>'event_id' AS ref, k.canonical, a.parents,
        l.alias, a.prefix
 FROM receipts r JOIN bot_runtime.telegram_delivery d
 ON d.id=r.doc->>'delivery_id' AND d.accepted=1 AND d.outcome='sent'
 AND d.message_id>0 AND d.message_id::text=r.doc->>'message_id'
 LEFT JOIN bot_runtime.signal_alias_keys k ON k.reference=r.doc->>'event_id'
 LEFT JOIN bot_runtime.signal_aliases a USING(canonical)
 LEFT JOIN bot_runtime.signal_alias_lookup l ON l.reference=k.reference
)
SELECT DISTINCT ON (coalesce(canonical,'unknown:'||id)) id,reported,ref,canonical,parents,alias
FROM accepted WHERE prefix LIKE 'C-%' OR canonical IS NULL
ORDER BY coalesce(canonical,'unknown:'||id),reported,id
"""

SCORE = """
SELECT d.signal_id,d.score,d.policy->>'version'
FROM brain_numeric.decisions d JOIN bot_runtime.signal_events e
 ON e.cursor=d.event_cursor AND e.signal_id=d.signal_id
WHERE d.feed=%s AND d.direction=%s AND d.strategy=%s AND d.timeframe=%s AND d.occurred_at=%s
 AND e.payload->>'origin'='live' AND e.payload->>'kind'='detected'
"""


def resolve(db, row):
    receipt, reported, ref, key, roots, alias = row
    if not key or not ref:
        return
    data = dict(id=key, alias=alias, receipt=receipt, reported=reported,
                parents=roots, market='crypto', score=None, links=[key])
    if key.startswith('follow:'):
        tracks = db.execute("""SELECT event,source,kind,direction,cursor_at,id,payload
          FROM bot_runtime.alert_followup_tracks WHERE event=%s AND status='triggered'
          ORDER BY id""", (ref.removeprefix('notification:'),)).fetchall()
        if (not tracks or len({r[:5] for r in tracks}) != 1 or
                set(roots)!={p.get('parent_event') or 'track:'+tid for *_,tid,p in tracks}):
            return
        event, feed, kind, side, at, _, _ = tracks[0]
        scores = []
        frames = []
        for *_, p in tracks:
            frames.append(p['timeframe'])
            if p['asset']['market'] != 'crypto':
                return
            parent = p.get('parent_event')
            rows = db.execute(SCORE+"""
              AND (e.payload->'evidence'->>%s)::numeric=%s::numeric
              AND d.signal_id=coalesce((SELECT canonical FROM bot_runtime.signal_alias_keys
                  WHERE reference=%s),d.signal_id)""",
                (feed, side, kind, p['timeframe'], p['parent_at'],
                 'price2' if kind=='rsi' else 'close', str(p['reference']),parent)).fetchall()
            if rows and (len(rows)==1 or kind=='rsi'):
                scores.extend(rows)
            else:
                scores.append((None,None,None))
        data.update(strategy=kind+'-followup', frame='5m', parentFrames=frames,
                    feed=feed, side=side, trigger=at, links=[event], tracks=sorted(r[5] for r in tracks),
                    triggers=[r[-1].get('trigger') or 'rsi-5m' for r in tracks])
    elif key.startswith('named:'):
        row = db.execute('SELECT payload::jsonb FROM bot_runtime.named_candle_signals WHERE id=%s',
                         (ref.rsplit(':',1)[-1],)).fetchone()
        if not row or 'named:'+row[0]['event_id']!=key:
            return
        p = row[0]
        data.update(strategy=p['strategy'],frame=p['timeframe'],feed=p['source'],
                    side=p['direction'],trigger=p['confirmed_at'],pattern=p['pattern_name'])
        return data
    elif key.startswith('strk-volume-v1:'):
        row = db.execute('SELECT payload FROM bot_runtime.strk_volume_signals WHERE id=%s',(key,)).fetchone()
        if not row:
            return
        p = row[0]
        data.update(strategy=p['strategy'],frame=p['timeframe'],feed=p['source'],
                    side='bullish',trigger=p['checkpoint']*1000)
        approval = db.execute("SELECT scores FROM brain_delivery.approvals WHERE event_id=%s AND channel='volume'",
                              (key,)).fetchone()
        if approval and len(approval[0])==1 and approval[0][0]['id']==key:
            data['score']=approval[0][0]['score']
        return data
    else:
        if key.startswith('chase:'):
            event = db.execute("SELECT event->'signal' FROM bot_runtime.chasing_outbox WHERE id=%s",(ref,)).fetchone()
            if not event or not event[0]:
                return
            p = event[0]
            data.update(strategy='chase-4h-5m',frame=p['timeframe'],side=p['direction'],
                        feed=p.get('source') or p['symbol'],trigger=p['confirmed_at'])
        else:
            event = db.execute("""SELECT payload FROM bot_runtime.signal_events WHERE signal_id=%s
              AND payload->>'origin'='live' AND payload->>'kind'='detected'
              ORDER BY cursor LIMIT 1""",(key,)).fetchone()
            if not event:
                return
            p = event[0]
            data.update(strategy=p['strategy'],frame=p['timeframe'],side=p['direction'],
                        feed=p['instrument']['source'],trigger=p['occurred_at'])
        scores = db.execute(SCORE+('' if key.startswith('chase:') else ' AND d.signal_id=%s'),
                (data['feed'],data['side'],data['strategy'],data['frame'],data['trigger'])+
                (() if key.startswith('chase:') else (key,))).fetchall()
        if len(scores)!=1:
            scores=[]
    if scores and len({r[2] for r in scores})==1 and all(
            v and not v.startswith('pending') and type(n)==int and 1<=n<=10 for _,n,v in scores):
        data.update(score=min(r[1] for r in scores), decisions=[r[0] for r in scores])
    return data


def export(db, since):
    reports, gaps = [], []
    for row in db.execute(RECEIPTS).fetchall():
        if row[1]<since:
            continue
        try:
            report = resolve(db,row)
        except (KeyError, TypeError, ValueError):
            report = None
        if (report and report['feed'] and report['side'] in ('bullish','bearish')
                and 0<report['trigger']<=report['reported']):
            reports.append(report)
        else:
            gaps.append(dict(receipt=row[0],reported=row[1],alias=row[-1]))
    return dict(reports=reports,unclassified=gaps,since=since)


if __name__=='__main__':
    import psycopg
    parser=argparse.ArgumentParser()
    parser.add_argument('--since-ms',required=True,type=int)
    with psycopg.connect(dbname='trading_runtime',options='-c default_transaction_read_only=on -c statement_timeout=15000') as db:
        db.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY')
        print(json.dumps(export(db,parser.parse_args().since_ms),allow_nan=False))
