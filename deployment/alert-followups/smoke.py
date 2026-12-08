"""Read-only live verification plus in-memory boundary/detector checks. No Store."""
from pathlib import Path
import hashlib,json,os,subprocess,time,sys
import psycopg
root=Path('/home/ido/apps/trading-bot-postgres');sys.path.insert(0,str(root))
from scanner import Candle,check_candles,detect
from platform_app import load_rules
import alert_followups as f
receipt=json.loads((root/'ALERT_FOLLOWUPS_DEPLOYMENT.json').read_text())
for name,digest in receipt['files'].items():
 assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,name
assert subprocess.check_output(['systemctl','--user','is-active','trading-bot-postgres.service'],text=True).strip()=='active'
assert subprocess.check_output(['systemctl','--user','is-active','trading-bot-api.service'],text=True).strip()=='active'
with psycopg.connect('dbname=trading_runtime',options='-c search_path=bot_runtime,pg_catalog') as db:
 db.execute('SET TRANSACTION READ ONLY')
 routes=db.execute('SELECT kind,chat,enabled,enrolled_at FROM alert_followup_routes ORDER BY kind').fetchall()
 assert [(k,c,e) for k,c,e,_ in routes]==[('pin-bars','-5446773708',True),('rsi','-5110493015',True)]
 assert all(at==receipt['enrolled_at'] for _,_,_,at in routes)
 tracks=db.execute('SELECT kind,status,count(*) FROM alert_followup_tracks GROUP BY kind,status').fetchall()
 status=json.loads(db.execute('SELECT payload FROM scanner_status WHERE id=1').fetchone()[0])
 config=json.loads(db.execute('SELECT payload FROM managed_config WHERE id=1').fetchone()[0])
 permissions=db.execute("SELECT has_table_privilege('trading_worker','bot_runtime.alert_followup_routes','SELECT'),has_table_privilege('trading_worker','bot_runtime.alert_followup_tracks','INSERT,UPDATE')").fetchone()
 assert permissions==(True,True)
base=1_800_000_000_000
asset=dict(id='SMOKE',provider='kraken',symbol='SMOKE/USD',exchange='Kraken',market='crypto')
t=dict(kind='rsi',direction='bullish',cursor_at=base,payload=dict(asset=asset,reference=100,parent_at=base,low=98,high=102))
c=Candle(base,base+300000,100,100.5,99.5,100)
assert f.cancellation(t,c) is None
assert f.cancellation(t,Candle(base,base+300000,100,100.5001,99.5,100)).startswith('favorable')
assert f.cancellation(t,Candle(base,base+300000,100,100.2,99,100)).startswith('adverse')
p=t|dict(kind='pin-bars')
assert f.cancellation(p,Candle(base,base+300000,100,100.2,97,98)) is None
assert f.cancellation(p,Candle(base,base+300000,100,100.2,97,97.9)).startswith('5m close')
closes=[100.]*260;closes[250:259]=[90,92,94,96,98,100,89,96,98]
bars=[]
for i,price in enumerate(closes[:257]):
 low=80 if i==250 else 79 if i==256 else price-1
 bars.append(Candle(base+(i-256)*300000,base+(i-255)*300000,
  100+(price-100)*.01,100+(price+1-100)*.01,100+(low-100)*.01,100+(price-100)*.01))
signals=detect(bars,load_rules()|dict(rsi_period=3),'smoke','5m',provisional=True)
assert f.evaluate(t,bars,signals)['status']=='triggered'
# Actual configured feed smoke: read prices only, without persisting findings.
from managed_assets import for_timeframe
candidates=[a for a in config['assets'] if a.get('enabled',True) and a.get('provider')=='kraken' and '1h' in a.get('timeframes',[])]
assert candidates,'No configured Kraken 1h feed available for read-only smoke'
a=for_timeframe(next((a for a in candidates if a['id']=='XRPUSD'),candidates[0]),'1h')
raw=f.fetch(a);closed=check_candles(raw,int(time.time()*1000))
assert len(closed)>=64
assert all(c.end-c.start<=300000 for c in closed)
result=dict(commit=receipt['commit'],verified_at=int(time.time()*1000),source_hashes='matched',services='active',
 routes=routes,permissions='passed',in_memory_boundary_and_divergence='passed',
 feed_smoke=dict(asset=a['id'],provider=a['provider'],closed_5m_candles=len(closed),last_closed_at=closed[-1].end),
 scanner_status_at=status.get('scanned_at'),phase=status.get('phase'),tracks=tracks,
 limits=['No synthetic Telegram messages/orders sent','Natural follow-up delivery not forced','Colmex 5m unavailable'])
print(json.dumps(result,indent=2))
