-- Linux only. No scanner or gateway permissions on the checkpoint.
CREATE TABLE api_private.config_checkpoint (
 id integer PRIMARY KEY CHECK(id=1), installation uuid NOT NULL,
 version bigint NOT NULL, hashes jsonb NOT NULL
);
REVOKE ALL ON api_private.config_checkpoint FROM PUBLIC;

-- Runtime-only enrichment. A slow or offline scanner must not block cloud edits.
ALTER FUNCTION public.dashboard_api(uuid,text,jsonb) RENAME TO dashboard_before_config_runtime;
REVOKE ALL ON FUNCTION public.dashboard_before_config_runtime(uuid,text,jsonb) FROM PUBLIC,authenticated;
CREATE FUNCTION public.dashboard_api(installation uuid,operation text,input jsonb DEFAULT '{}')
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 IF operation <> '/api/config-runtime' THEN
  RETURN public.dashboard_before_config_runtime($1,$2,$3);
 END IF;
 IF auth.uid() IS NULL OR NOT public.dashboard_can_view($1)
 OR NOT EXISTS(SELECT FROM bot_runtime.runtime_control c WHERE c.installation=$1 AND c.enabled)
 THEN RAISE insufficient_privilege; END IF;
 IF input->>'section'='/api/assets' THEN
  RETURN jsonb_build_object(
   'applied_revision',(SELECT applied_revision FROM bot_runtime.managed_config WHERE id=1),
   'coverage',(SELECT payload::jsonb->'coverage' FROM bot_runtime.scanner_status WHERE id=1),
   'daily_selection',(SELECT payload::jsonb FROM bot_runtime.daily_universe ORDER BY session DESC LIMIT 1),
   'weekly_stock_selection',(SELECT payload::jsonb FROM bot_runtime.weekly_stock_screen ORDER BY day DESC LIMIT 1));
 END IF;
 IF input->>'section'='/api/chasing-settings' THEN
  RETURN jsonb_build_object('sessions',public.dashboard_before_config_runtime($1,'/api/chasing-settings','{}')->'sessions');
 END IF;
 RAISE insufficient_privilege;
END $$;
REVOKE ALL ON FUNCTION public.dashboard_api(uuid,text,jsonb) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.dashboard_api(uuid,text,jsonb) TO authenticated;

CREATE ROLE config_receiver LOGIN NOINHERIT;
-- Production revokes the default PUBLIC database connection privilege.
DO $$BEGIN
 EXECUTE format('GRANT CONNECT ON DATABASE %I TO config_receiver',current_database());
END$$;
GRANT USAGE ON SCHEMA api_private, bot_runtime, auth TO config_receiver;
GRANT SELECT,INSERT,UPDATE ON api_private.config_checkpoint TO config_receiver;
GRANT SELECT ON auth.users,public.dashboard_installations,public.dashboard_members,
 api_private.clerk_identities,bot_runtime.runtime_control,bot_runtime.managed_config,
 bot_runtime.colmex_requests TO config_receiver;
GRANT SELECT,INSERT,UPDATE ON public.dashboard_display,bot_runtime.telegram_group_sound,public.telegram_routes,public.telegram_recipients,
 public.telegram_alert_preferences,public.chasing_preferences,public.crypto_auto_chase_preferences,
 bot_runtime.telegram_asset_subscriptions,bot_runtime.near_group_preferences TO config_receiver;
DO $$DECLARE rel regclass; BEGIN
 FOREACH rel IN ARRAY ARRAY['public.dashboard_display'::regclass,'public.dashboard_members'::regclass,'public.dashboard_installations'::regclass,
  'public.telegram_routes'::regclass,'public.telegram_recipients'::regclass,
  'public.telegram_alert_preferences'::regclass,'public.chasing_preferences'::regclass,
  'public.crypto_auto_chase_preferences'::regclass] LOOP
  EXECUTE format('CREATE POLICY receiver ON %s TO config_receiver USING(true) WITH CHECK(true)',rel);
 END LOOP;
END$$;
-- Restrict the receiver to one config row. Never grant access to runtime_records itself.
CREATE FUNCTION api_private.apply_assets(new_revision bigint,new_config jsonb,inst uuid)
RETURNS void LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
BEGIN
 UPDATE bot_runtime.runtime_records SET payload=jsonb_build_object('revision',new_revision,'config',new_config)
 WHERE kind='config' AND key='current' AND installation=inst AND (payload->>'revision')::bigint<new_revision;
 IF NOT FOUND THEN RAISE EXCEPTION 'Missing or stale configuration'; END IF;
END $$;
REVOKE ALL ON FUNCTION api_private.apply_assets(bigint,jsonb,uuid) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION api_private.apply_assets(bigint,jsonb,uuid) TO config_receiver;
