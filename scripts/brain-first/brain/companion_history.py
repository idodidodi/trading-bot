import psycopg
from brain.delivery import connect, observations
def history():
 with psycopg.connect('dbname=trading_runtime',options='-c search_path=bot_runtime,pg_catalog -c default_transaction_read_only=on -c statement_timeout=8000') as db:
  db.execute('set transaction isolation level repeatable read')
  start=int(db.execute("select extract(epoch from now()-interval '30 days')*1000").fetchone()[0])
  routes=db.execute("""select r.symbol,r.since_ms,r.pb_since_ms,s.cursor_ms
  from main_demo_routes r left join main_demo_state s using(symbol,since_ms) where r.enabled""").fetchall()
  assets=db.execute("""select a->>'symbol',a->'scan_strategies',revision=applied_revision,a->>'companion_log_only'='true'
  from managed_config,jsonb_array_elements(payload::jsonb->'assets') a
  where a->>'provider'='kraken' and a->>'enabled'='true'""").fetchall()
  sources=['kraken:Kraken:'+s for s,_,_,private in assets if private]
  regular=db.execute("""with latest as (
    select distinct on(signal_id) payload from signal_events
    where exists(select from brain_numeric.decisions d where d.signal_id=signal_events.signal_id
                 and d.score between 1 and 10 and (d.policy->>'version')<>'' and (d.policy->>'version') not like 'pending%%')
    and published_at >= %s and payload->>'origin'='live'
      and payload#>>'{instrument,source}'=any(%s::text[])
      and (payload->>'occurred_at')::bigint >= %s
    order by signal_id,cursor desc
  )
  select split_part(payload#>>'{instrument,source}',':',3),
         (payload->>'occurred_at')::bigint,payload->>'direction',payload->>'strategy',
         payload->>'timeframe',payload->>'kind',payload#>>'{evidence,signal_status}',payload->>'signal_id'
  from latest order by 2 desc""",(start,sources,start)).fetchall() if sources else []
  if regular:
   scores=dict(db.execute('select signal_id,score from brain_numeric.decisions where signal_id=any(%s::text[])',([r[-1] for r in regular],)))
   regular=[(*r,scores[r[-1]]) for r in regular]
  groups=db.execute('select kind,chat from alert_followup_routes where enabled').fetchall()
  direct=db.execute("""select symbol,close_ms,direction,kind,parents from main_demo_events where close_ms>=%s
  union all select symbol,close_ms,direction,strategy,parents from main_demo_pb_events where close_ms>=%s""",(start,start)).fetchall()
  tracks=db.execute("""select payload->'asset'->>'symbol',cursor_at,direction,kind,payload->>'timeframe',
  (payload->>'parent_at')::bigint,status,event,chat,reason
  from alert_followup_tracks where cursor_at>=%s and payload->'asset'->>'provider'='kraken'""",(start,)).fetchall()
  volume=db.execute("""select id,(payload->>'checkpoint')::bigint*1000,status from strk_volume_signals
  where created_at>=now()-interval '30 days'""").fetchall()
  with connect() as ledger:
   observations(ledger,[r[7] for r in regular])
   cutover=ledger.execute("SELECT extract(epoch from min(at))*1000 FROM audit WHERE action='installed'").fetchone()[0]
   approved=set(r[0] for r in ledger.execute("SELECT event_id FROM approvals WHERE expires_ms >= %s",(start,)))
  # Preserve legacy history. New trade candidates only appear after release.
  direct=[r for r in direct if r[1]<cutover or
          f'main-demo-followups-v1:{r[0]}:{r[1]}:{r[2]}'+(':rsi-pb' if r[3]=='rsi-pb' else '') in approved]
  tracks=[r for r in tracks if r[1]<cutover or r[7] in approved or r[6]!='triggered']
  volume=[r for r in volume if r[1]<cutover or r[0] in approved]
  return dict(regular=regular,routes=routes,assets=assets,groups=groups,direct=direct,tracks=tracks,volume=volume)
