"""Compile a config-only psql script from a disposable migrated PostgreSQL fixture."""
import os
import subprocess

import psycopg

# No histories, sessions, event rows, device keys, brokers or token hashes.
TABLES = {
    'public.dashboard_display': 'installation,user_id',
    'bot_runtime.telegram_group_sound': 'installation',
    'public.telegram_routes': 'installation',
    'public.telegram_recipients': 'installation,user_id',
    'public.telegram_alert_preferences': 'installation,user_id',
    'public.chasing_preferences': 'installation,user_id',
    'public.crypto_auto_chase_preferences': 'installation,user_id',
    'bot_runtime.telegram_asset_subscriptions': 'chat,asset',
    'bot_runtime.near_group_preferences': 'chat,asset',
    'bot_runtime.colmex_requests': 'user_id',
}
IDENTITY = ['auth.users', 'public.dashboard_installations', 'public.dashboard_members',
            'api_private.clerk_identities', 'bot_runtime.runtime_control']
MANAGED = 'bot_runtime.managed_config'
ROUTES = {
    '/api/assets': 'bot_runtime.asset_api',
    '/api/near-alerts': 'public.dashboard_api_before_group_sound',
    '/api/telegram-group-sound': 'public.dashboard_api',
    '/api/display': 'public.display_settings',
    '/api/telegram-alerts': 'public.dashboard_api_before_near_preferences',
    '/api/telegram-routing': 'public.dashboard_api_before_rsi_pb',
    '/api/chasing-settings': 'public.dashboard_api_before_crypto_auto_chase',
    '/api/chasing-registration': 'public.dashboard_api_before_crypto_auto_chase',
    '/api/crypto-auto-chase-settings': 'public.dashboard_api_before_colmex',
}


def compile_schema():
    if os.getenv('PGDATABASE') != 'trading_bot_test' or not os.getenv('PGHOST','').startswith('/'):
        raise SystemExit('Requires a disposable local Unix socket fixture, trading_bot_test')
    tables = [*IDENTITY, MANAGED, *TABLES]
    dump = subprocess.check_output(
        ['pg_dump','--schema-only','--no-owner','--no-acl','--no-comments',
         *['--table='+name for name in tables]], text=True)
    # Dashboard policies in the fixture reference legacy roles. The gateway only
    # has EXECUTE on one function. Base tables remain private, including RLS.
    print("""\\set ON_ERROR_STOP on
BEGIN;
CREATE SCHEMA auth;
CREATE SCHEMA api_private;
CREATE SCHEMA bot_runtime;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
ALTER DEFAULT PRIVILEGES REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC;
""")
    for line in dump.splitlines():
        if not line.startswith('CREATE POLICY '):
            print(line)
    print("""
SET search_path=public,pg_catalog;
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS
$$SELECT nullif(current_setting('request.jwt.claim.sub',true),'')::uuid$$;
CREATE TABLE api_private.head(id int PRIMARY KEY CHECK(id=1), rev bigint NOT NULL);
INSERT INTO api_private.head VALUES (1,1);
CREATE VIEW bot_runtime.runtime_records AS
 SELECT c.installation,'config'::text kind,'current'::text key,
 jsonb_build_object('revision',m.revision,'applied_revision',m.applied_revision,'config',m.payload::jsonb) payload,
 now() updated_at,0::bigint change_sequence
 FROM bot_runtime.managed_config m CROSS JOIN bot_runtime.runtime_control c;
CREATE FUNCTION api_private.save_assets() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 UPDATE bot_runtime.managed_config SET revision=(NEW.payload->>'revision')::bigint,
  payload=(NEW.payload->'config')::text WHERE id=1 AND revision=(OLD.payload->>'revision')::bigint;
 IF NOT FOUND THEN RAISE EXCEPTION 'Stale revision'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER save INSTEAD OF UPDATE ON bot_runtime.runtime_records
 FOR EACH ROW EXECUTE FUNCTION api_private.save_assets();
-- Runtime sessions are queried on Linux only.
CREATE VIEW bot_runtime.chasing_sessions AS SELECT NULL::uuid installation,
 NULL::uuid user_id,NULL::jsonb state WHERE false;
""")
    with psycopg.connect('') as db:
        for name in ['public.dashboard_can_view','public.dashboard_can_edit',
                     'public.dashboard_validate_scan_strategies','public.dashboard_validate_provider_asset',
                     'public.telegram_read_routes','public.telegram_route_keys',*dict.fromkeys(ROUTES.values())]:
            definition, = db.execute('SELECT pg_get_functiondef(%s::regproc)', (name,)).fetchone()
            for path, fn in ROUTES.items():
                if name == fn and path not in definition:
                    raise ValueError('Changed SQL migration order: '+path)
            print(definition+';')
    print("""
CREATE ROLE config_gateway LOGIN NOINHERIT;
ALTER ROLE config_gateway SET statement_timeout='10s';
CREATE ROLE config_replica LOGIN NOINHERIT;
GRANT USAGE ON SCHEMA api_private,bot_runtime,auth TO config_replica;
GRANT SELECT,UPDATE(rev) ON api_private.head TO config_replica;
GRANT UPDATE(revision,payload) ON bot_runtime.managed_config TO config_replica;
GRANT INSERT,UPDATE ON bot_runtime.colmex_requests TO config_replica;
""")
    for table in tables:
        print(f'GRANT SELECT ON {table} TO config_replica;')
        print(f'CREATE POLICY replica_read ON {table} FOR SELECT TO config_replica USING(true);')
    print("""
-- This cloud-only deny list is deliberately excluded from replication.
CREATE TABLE api_private.settings_revocations (
 user_id uuid PRIMARY KEY REFERENCES auth.users(id), revoked_at timestamptz NOT NULL DEFAULT now()
);
REVOKE ALL ON api_private.settings_revocations FROM PUBLIC,config_gateway,config_replica;
CREATE FUNCTION api_private.config_request(iss text, subject_id text, inst uuid, op text, body jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE who uuid; result jsonb; version bigint;
BEGIN
 -- Serialize writes against a revocation before checking permission.
 IF body <> '{}' THEN PERFORM 1 FROM api_private.head FOR UPDATE; END IF;
 SELECT user_id INTO who FROM api_private.clerk_identities
 WHERE issuer=iss AND subject=subject_id AND enabled;
 PERFORM set_config('request.jwt.claim.sub',who::text,true);
 IF who IS NULL OR NOT public.dashboard_can_view(inst)
 OR EXISTS(SELECT FROM api_private.settings_revocations r WHERE r.user_id=who)
 OR NOT EXISTS(SELECT FROM bot_runtime.runtime_control WHERE installation=inst AND enabled)
 OR jsonb_typeof(body) IS DISTINCT FROM 'object' THEN
   RAISE insufficient_privilege;
 END IF;
 CASE op""")
    for path, fn in ROUTES.items():
        print(f" WHEN '{path}' THEN result:={fn}(inst,op,body);")
    print("""
 ELSE RAISE insufficient_privilege;
 END CASE;
 IF body <> '{}' AND NOT result ? 'error' THEN
  UPDATE api_private.head SET rev=rev+1 RETURNING rev INTO version;
 ELSE SELECT rev INTO version FROM api_private.head; END IF;
 RETURN jsonb_build_object('version',version,'result',result);
END $$;
REVOKE ALL ON ALL FUNCTIONS IN SCHEMA public,bot_runtime,api_private,auth FROM PUBLIC;
GRANT USAGE ON SCHEMA api_private TO config_gateway;
GRANT EXECUTE ON FUNCTION api_private.config_request(text,text,uuid,text,jsonb) TO config_gateway;
COMMIT;""")


if __name__ == '__main__':
    compile_schema()
