"""Apply an approved, hash-guarded additive source release to the existing worker."""
from pathlib import Path
import hashlib,json,os,shutil,subprocess,sys,time,urllib.request
import psycopg
root=Path('/home/ido/apps/trading-bot-postgres')
release=Path(__file__).resolve().parent
manifest=json.loads((release/'manifest.json').read_text())
sha=(release/'COMMIT').read_text().strip()
files=['scanner.py','platform_app.py','candle_strategy.py','telegram_routing.py','alert_followups.py']
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest() if p.exists() else None
for name in files:
 expected=manifest['files'][name]
 assert digest(root/name)==expected.get('before_sha256'), 'Production source drift: '+name
 assert digest(release/name)==expected['after_sha256'], 'Release mismatch: '+name
 compile((release/name).read_text(),name,'exec')
assert digest(release/'cloud/alert-followups.sql')==manifest['files']['cloud/alert-followups.sql']['after_sha256']
with psycopg.connect('dbname=trading_runtime',options='-c search_path=bot_runtime,pg_catalog') as db:
 assert db.execute("SELECT to_regclass('bot_runtime.alert_followup_routes')").fetchone()[0] is None,'Already provisioned; inspect before retry'
 assert db.execute("SELECT has_schema_privilege(current_user,'bot_runtime','CREATE')").fetchone()[0]
 before=db.execute('SELECT revision,applied_revision FROM managed_config WHERE id=1').fetchone()
 worker_role=db.execute("SELECT has_table_privilege('trading_worker','bot_runtime.notification_queue','INSERT')").fetchone()[0]
 assert worker_role
settings={}
for line in Path('/home/ido/.config/FamilyTradingBotPostgres/worker.env').read_text().splitlines():
 if '=' in line and not line.lstrip().startswith('#'):
  key,value=line.split('=',1);settings[key.strip()]=value.strip().strip('\"\'')
token=settings['TELEGRAM_BOT_TOKEN']
for chat,title in [('-5446773708','Pinbar Follow-ups'),('-5110493015','RSI Follow-ups')]:
 def call(method,payload):
  request=urllib.request.Request('https://api.telegram.org/bot'+token+'/'+method,data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
  try:return json.load(urllib.request.urlopen(request,timeout=20))['result']
  except Exception:raise RuntimeError('Read-only Telegram verification failed') from None
 info=call('getChat',{'chat_id':chat});member=call('getChatMember',{'chat_id':chat,'user_id':int(token.split(':')[0])})
 assert str(info['id'])==chat and info['title']==title
 assert member['status'] in ('member','administrator','creator')
 assert info.get('permissions',{}).get('can_send_messages',True)
print('Preflight passed: source hashes, PostgreSQL privileges, group identities and bot membership.',flush=True)
if '--apply' not in sys.argv:sys.exit(0)
backup=root/'backups'/('alert-followups-'+str(int(time.time())))
backup.mkdir(parents=True,mode=0o700)
for name in files:
 if (root/name).exists():shutil.copy2(root/name,backup/name)
# New tables only: snapshot related existing schemas without requesting access
# to unrelated, separately owned tables. Existing table definitions are untouched.
with (backup/'schema-before.sql').open('wb') as output:
 subprocess.run(['pg_dump','--schema-only','--table=bot_runtime.notification_queue',
                 '--table=bot_runtime.telegram_event_routes','--table=bot_runtime.managed_config',
                 '--dbname=trading_runtime'],stdout=output,check=True)
subprocess.run(['systemctl','--user','stop','trading-bot-postgres.service'],check=True)
try:
 # SQL provisions disabled routes. No existing alerts/settings are changed.
 with psycopg.connect('dbname=trading_runtime',autocommit=True) as db:
  db.execute((release/'cloud/alert-followups.sql').read_text(),prepare=False)
 for name in files:
  staged=root/(name+'.followup-new');shutil.copy2(release/name,staged);os.replace(staged,root/name)
 # Validate imports using the installed environment, without creating a Store,
 # acquiring worker ownership, scanning or sending anything.
 subprocess.run([str(root/'.venv/bin/python'),'-c','import alert_followups, scanner, platform_app, telegram_routing; assert callable(alert_followups.run_due)'],cwd=root,check=True)
 with psycopg.connect('dbname=trading_runtime',options='-c search_path=bot_runtime,pg_catalog') as db:
  enrolled=int(time.time()*1000)
  db.execute('UPDATE alert_followup_routes SET enabled=true,enrolled_at=%s WHERE kind IN (%s,%s)',(enrolled,'rsi','pin-bars'))
  assert db.execute('SELECT revision,applied_revision FROM managed_config WHERE id=1').fetchone()==before
 receipt=dict(commit=sha,branch='codex/rsi-pinbar-followups',enrolled_at=enrolled,backup=str(backup),
   service='trading-bot-postgres.service',source_mode='hash-guarded patch preserving existing production source',
   files={name:digest(root/name) for name in files},groups={'pin-bars':'-5446773708','rsi':'-5110493015'},verification='restart and smoke verification pending')
 (root/'ALERT_FOLLOWUPS_DEPLOYMENT.json').write_text(json.dumps(receipt,indent=2)+'\n')
except Exception:
 # Disable only this feature, restore the previous source, preserve new tables.
 with psycopg.connect('dbname=trading_runtime',options='-c search_path=bot_runtime,pg_catalog') as db:
  if db.execute("SELECT to_regclass('bot_runtime.alert_followup_routes')").fetchone()[0]:db.execute('UPDATE alert_followup_routes SET enabled=false')
 for name in files:
  if (backup/name).exists():shutil.copy2(backup/name,root/name)
  elif (root/name).exists():(root/name).unlink()
 raise
finally:
 subprocess.run(['systemctl','--user','start','trading-bot-postgres.service'],check=True)
print('Approved source installed; routes activated; existing worker restarted. Commit:',sha,flush=True)
