"""Single-installation replication. All connections supplied by the operator."""
from datetime import datetime, timezone
import hashlib
import json
import os
import re
import time
import uuid
from urllib.parse import urlparse

import psycopg
from psycopg.types.json import Jsonb

from schema import TABLES, IDENTITY, MANAGED

COLMEX = 'bot_runtime.colmex_requests'
COLUMNS = {
    'public.dashboard_display': 'installation,user_id,revision,compact',
    'bot_runtime.telegram_group_sound': 'installation,revision,silent',
    'auth.users': 'id',
    'public.dashboard_installations': 'id,owner_id',
    'public.dashboard_members': 'installation,user_id,role,created_at',
    'api_private.clerk_identities': 'issuer,subject,user_id,enabled',
    'bot_runtime.runtime_control': 'id,installation,enabled',
    MANAGED: 'id,revision,payload',
    'public.telegram_routes': 'installation,revision,routes',
    'public.telegram_recipients': 'installation,user_id,telegram_user_id,routes,created_at',
    'public.telegram_alert_preferences': 'installation,user_id,revision,enabled,silent,quiet_hours',
    'public.chasing_preferences': 'installation,user_id,revision,stop_pct,created_at,chasing,live_positions',
    'public.crypto_auto_chase_preferences': 'installation,user_id,enabled,revision,created_at',
    'bot_runtime.telegram_asset_subscriptions': 'chat,asset,timeframes,enabled,created_at',
    'bot_runtime.near_group_preferences': 'chat,asset,revision,subscriptions,enrolled',
    COLMEX: 'user_id,revision,symbols',
}


def check_config(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if re.search(r'password|token|secret|credential|private.key|api.key|dsn|webhook', key, re.I):
                raise ValueError('Sensitive configuration field')
            check_config(item)
    elif isinstance(value, list):
        for item in value:
            check_config(item)
    elif isinstance(value, str) and ('://' in value or 'PRIVATE KEY' in value):
        raise ValueError('Unexpected URL or key in settings')


def snapshot(db, installation):
    db.execute("SET LOCAL TIME ZONE 'UTC'")
    data = {}
    for table, fields in COLUMNS.items():
        # Table and column identifiers are constants, never derived from a snapshot.
        order = TABLES.get(table, fields)
        data[table] = db.execute(
            f"SELECT coalesce(jsonb_agg(to_jsonb(t)), '[]')::text FROM "
            f"(SELECT {fields} FROM {table} ORDER BY {order}) t").fetchone()[0]
    if json.loads(data['bot_runtime.runtime_control']) != [
            dict(id=1, installation=installation, enabled=True)]:
        raise ValueError('Wrong or disabled runtime')
    installs = json.loads(data['public.dashboard_installations'])
    if len(installs)!=1 or installs[0]['id']!=installation:
        raise ValueError('Single installation required')
    managed, = json.loads(data[MANAGED])
    cfg = json.loads(managed['payload'])
    if not isinstance(cfg.get('assets'),list) or not cfg['assets']:
        raise ValueError('Missing assets')
    check_config(cfg)
    for table in ('public.telegram_routes','public.telegram_recipients'):
        check_config(json.loads(data[table]))
    return data


def fingerprint(data):
    return {name: hashlib.sha256(raw.encode()).hexdigest() for name,raw in data.items()}


def put(db, name, raw, initial=False):
    fields = COLUMNS[name]
    values = fields
    if name == MANAGED and not initial:
        row, = json.loads(raw)
        db.execute('UPDATE bot_runtime.managed_config SET revision=%s,payload=%s WHERE id=1',
                   (row['revision'],row['payload']))
        return
    if name == MANAGED:
        fields += ',applied_revision'
        values += ',0'
    conflict = ''
    if not initial:
        keys = TABLES.get(name, 'id')
        updates = ','.join(f'{k}=excluded.{k}' for k in fields.split(',') if k not in keys.split(',') and k!='applied_revision')
        conflict = f' ON CONFLICT ({keys}) DO UPDATE SET {updates}'
    db.execute(f'INSERT INTO {name} ({fields}) SELECT {values} FROM '
               f'jsonb_populate_recordset(NULL::{name},%s::jsonb)'+conflict, (raw,))


def checkpoint(db, installation, version, data):
    db.execute('INSERT INTO api_private.config_checkpoint VALUES(1,%s,%s,%s) '
               'ON CONFLICT(id) DO UPDATE SET version=excluded.version,hashes=excluded.hashes',
               (installation,version,Jsonb(fingerprint(data))))


def seed(local, cloud, installation):
    """Explicit one-time operation on a fresh target with config writes paused."""
    data = snapshot(local, installation)
    if cloud.execute('SELECT 1 FROM bot_runtime.runtime_control').fetchone():
        raise ValueError('Target already initialized')
    # Child settings may already exist when restoring an installation.
    for name in [*IDENTITY, MANAGED, *TABLES]:
        put(cloud,name,data[name],True)
    if snapshot(cloud,installation)!=data:
        raise ValueError('Initial parity failed')
    checkpoint(local,installation,1,data)


def get_checkpoint(local, installation):
    row = local.execute('SELECT version,hashes FROM api_private.config_checkpoint '
                        'WHERE installation=%s', (installation,)).fetchone()
    if not row:
        raise ValueError('Missing checkpoint')
    return row


def log_revision(event, revision):
    print(json.dumps(dict(event=event, revision=int(revision),
                          utc=datetime.now(timezone.utc).isoformat())), flush=True)


def reconcile(local, cloud, installation):
    version, baseline = get_checkpoint(local, installation)
    current = cloud.execute('SELECT rev FROM api_private.head WHERE id=1 FOR UPDATE').fetchone()[0]
    if current < version:
        raise ValueError('Cloud rollback')
    local.execute('SELECT pg_advisory_xact_lock(714269001)')
    local.execute('SELECT pg_advisory_xact_lock(714269024)')
    before = snapshot(local, installation)
    # Duplicate wakeups and hourly integrity checks need only the head query.
    if current == version and fingerprint(before)==baseline and cloud.execute(
            'SELECT installation FROM bot_runtime.runtime_control WHERE enabled').fetchone()==(uuid.UUID(installation),):
        return
    log_revision('config_received', current)
    remote = snapshot(cloud, installation)
    expected = dict(remote)
    pushed = False
    for name in COLUMNS:
        if before[name] == remote[name]:
            continue
        if name in IDENTITY:
            raise ValueError('Membership drift')
        if fingerprint({name:before[name]})[name] != baseline[name]:
            if name not in (MANAGED,COLMEX) or fingerprint({name:remote[name]})[name]!=baseline[name]:
                raise ValueError('Concurrent config edits')
            if name==MANAGED and json.loads(before[name])[0]['revision']<=json.loads(remote[name])[0]['revision']:
                raise ValueError('Local revision rollback')
            put(cloud,name,before[name])
            expected[name]=before[name]
            pushed=True
        elif name==MANAGED:
            row, = json.loads(remote[name])
            if row['revision']<=json.loads(before[name])[0]['revision']:
                raise ValueError('Remote revision rollback')
            # Keep the scanner's applied revision and reuse its cleanup/history trigger.
            local.execute('SELECT api_private.apply_assets(%s::bigint,%s::jsonb,%s)',
                          (row['revision'],row['payload'],installation))
        elif name==COLMEX:
            raise ValueError('Unexpected remote catalogue edit')
        else:
            put(local,name,remote[name])
    if pushed:
        current=cloud.execute('UPDATE api_private.head SET rev=rev+1 RETURNING rev').fetchone()[0]
    if snapshot(local,installation)!=expected or snapshot(cloud,installation)!=expected:
        raise ValueError('Parity failure or unsupported deletion')
    checkpoint(local,installation,current,expected)
    return current


def connect(key):
    options=psycopg.conninfo.conninfo_to_dict(os.environ[key])
    if key=='CONFIG_LOCAL_DSN' and (options.get('host')!='127.0.0.1' or options.get('hostaddr')
            or options.get('dbname')!='trading_runtime'):
        raise ValueError('Expected loopback trading_runtime')
    if key=='CONFIG_NEON_DSN' and (options.get('sslmode')!='verify-full' or
            not options.get('host','').endswith('.neon.tech') or options.get('hostaddr')):
        raise ValueError('Expected a verified Neon hostname')
    return psycopg.connect(os.environ[key],connect_timeout=8,
        options='-c statement_timeout=10000 -c lock_timeout=3000 -c idle_in_transaction_session_timeout=30000')


def run_once(initial=False, local_only=False):
    installation=os.environ['CONFIG_INSTALLATION']
    with connect('CONFIG_LOCAL_DSN') as local:
        local.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
        if not initial and local.execute("SELECT current_user").fetchone()[0]!='config_receiver':
            raise ValueError('Expected receiver login')
        if local_only and get_checkpoint(local,installation)[1]==fingerprint(snapshot(local,installation)):
            return
        # Commit cloud first. Repeating identical data after a crash is harmless.
        with connect('CONFIG_NEON_DSN') as cloud:
            cloud.execute('SET TRANSACTION ISOLATION LEVEL REPEATABLE READ')
            if not initial and cloud.execute("SELECT current_user").fetchone()[0]!='config_replica':
                raise ValueError('Expected replica login')
            revision=(seed if initial else reconcile)(local,cloud,installation)
    # Report success only after both database contexts committed.
    if revision is not None:
        log_revision('config_applied', revision)


def listen():
    from websockets.sync.client import connect as subscribe
    url=os.environ['CONFIG_EVENTS']
    if urlparse(url).scheme!='wss' or urlparse(url).path!='/changes':
        raise ValueError('Expected secure change endpoint')
    delay=5
    fallback=0
    while True:
        try:
            with subscribe(url,additional_headers={'Authorization':'Bearer '+os.environ['CONFIG_SYNC_SECRET']},
                           max_size=128,proxy=None) as socket:
                # Subscribe first so changes during catch-up aren't lost.
                run_once()
                audit=time.monotonic()+3600
                while True:
                    try:
                        if socket.recv(timeout=30)!='changed':
                            raise ValueError('Invalid event')
                        run_once()
                        delay=5
                    except TimeoutError:
                        delay=5
                        due=time.monotonic()>=audit
                        run_once(local_only=not due)
                        if due:
                            audit=time.monotonic()+3600
        except Exception as exc:
            print('Configuration sync paused:',type(exc).__name__,flush=True)
            if time.monotonic()>=fallback:
                fallback=time.monotonic()+3600
                try:
                    run_once()
                except Exception as failure:
                    print('Snapshot unavailable:',type(failure).__name__,flush=True)
            time.sleep(delay)
            delay=min(delay*2,3600)


if __name__=='__main__':
    import sys
    if sys.argv[1:]==['listen']:
        listen()
    elif sys.argv[1:]==['seed-empty']:
        run_once(initial=True)
    else:
        raise SystemExit('Explicitly select seed-empty or listen')
