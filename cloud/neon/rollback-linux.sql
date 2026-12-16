-- After freezing cloud edits, reconciling both copies and stopping the bridge.
-- Keep preferences, receipts and history intact. Revoke only the new login.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout='2s';
ALTER ROLE config_receiver NOLOGIN;
REVOKE ALL ON FUNCTION public.dashboard_api(uuid,text,jsonb) FROM authenticated;
ALTER FUNCTION public.dashboard_api(uuid,text,jsonb) RENAME TO dashboard_retired_config;
ALTER FUNCTION public.dashboard_before_config_runtime(uuid,text,jsonb) RENAME TO dashboard_api;
GRANT EXECUTE ON FUNCTION public.dashboard_api(uuid,text,jsonb) TO authenticated;
COMMIT;
