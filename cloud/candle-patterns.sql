-- Apply after ma-cross.sql and postgres-worker-role.sql on the existing Linux
-- PostgreSQL database. Adds an opt-in strategy; no group IDs or asset defaults.
BEGIN;
CREATE TABLE IF NOT EXISTS bot_runtime.candle_pattern_state(
 feed text,timeframe text,last_end bigint,PRIMARY KEY(feed,timeframe));
CREATE TABLE IF NOT EXISTS bot_runtime.candle_pattern_signals(
 id text PRIMARY KEY,confirmed_at bigint,payload text NOT NULL);
CREATE INDEX IF NOT EXISTS candle_pattern_confirmed
 ON bot_runtime.candle_pattern_signals(confirmed_at DESC,id);
CREATE INDEX IF NOT EXISTS candle_pattern_setup
 ON bot_runtime.candle_pattern_signals((payload::jsonb->>'scan_feed'),
     (payload::jsonb->>'setup_id'), (payload::jsonb->>'stage'));
REVOKE ALL ON bot_runtime.candle_pattern_state,bot_runtime.candle_pattern_signals
 FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE
 ON bot_runtime.candle_pattern_state,bot_runtime.candle_pattern_signals TO trading_worker;

-- Extend the installed validator without changing the default strategy list or
-- existing managed assets. Preserve other locally installed strategy choices.
DO $migration$
DECLARE target regprocedure; definition text; found boolean:=false;
BEGIN
 target:='public.dashboard_validate_scan_strategies(jsonb)'::regprocedure;
 definition:=pg_get_functiondef(target);
 IF position($needle$'candle-patterns'$needle$ IN definition)=0 THEN
  IF definition !~* 's[[:space:]]+not[[:space:]]+in[[:space:]]*[(]' THEN
   RAISE EXCEPTION 'Unexpected scan strategy validator';
  END IF;
  definition:=regexp_replace(definition,'(s[[:space:]]+not[[:space:]]+in[[:space:]]*[(])',
   $replacement$\1'candle-patterns',$replacement$,'i');
  EXECUTE definition;
 END IF;

 -- This is a shared-only category. telegram_route_keys() is deliberately not
 -- extended: it governs personal subscription/preferences, which cannot opt in
 -- to this dedicated group through another destination.
 FOR target IN SELECT p.oid::regprocedure FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
 WHERE n.nspname='public' AND p.proname LIKE 'dashboard_api%' LOOP
  definition:=pg_get_functiondef(target);
  IF definition ~* 'k[[:space:]]+not[[:space:]]+in[[:space:]]*[(]' THEN
   IF position($needle$'candle-patterns'$needle$ IN definition)=0 THEN
    definition:=regexp_replace(definition,'(k[[:space:]]+not[[:space:]]+in[[:space:]]*[(])',
     $replacement$\1'candle-patterns',$replacement$,'i');
    EXECUTE definition;
   END IF;
   found:=true;
  END IF;
 END LOOP;
 IF NOT found THEN RAISE EXCEPTION 'Telegram route validator not found';END IF;

 target:='bot_runtime.api(uuid,text,jsonb)'::regprocedure;
 definition:=pg_get_functiondef(target);
 -- Add a separate branch after the existing authentication/editability guards.
 -- Never rewrite the installed multi-strategy path list: production may contain
 -- later trend-pin-bar handlers and additional wrappers that must be preserved.
 IF position($needle$IF path='/api/candle-patterns' THEN$needle$ IN definition)=0 THEN
  IF position($anchor$IF path='/api/assets' THEN$anchor$ IN definition)=0 THEN
   RAISE EXCEPTION 'Unexpected runtime API dispatch anchor';
  END IF;
  definition:=replace(definition,$anchor$IF path='/api/assets' THEN$anchor$,
   $branch$IF path='/api/candle-patterns' THEN
    SELECT coalesce(jsonb_agg(v.payload::jsonb),'[]') INTO items FROM (
     SELECT payload FROM bot_runtime.candle_pattern_signals
     ORDER BY confirmed_at DESC,id LIMIT 51 OFFSET page*50) v;
    SELECT payload::jsonb INTO current_value FROM bot_runtime.scanner_status WHERE id=1;
    RETURN jsonb_build_object('strategy','candle-patterns',
     'signals',CASE WHEN jsonb_array_length(items)>50 THEN items-50 ELSE items END,
     'has_more',jsonb_array_length(items)>50,
     'coverage',coalesce((SELECT jsonb_agg(v||coalesce(v->'candle_patterns','{}'))
      FROM jsonb_array_elements(current_value->'coverage') a(v)),'[]'),
     'scanned_at',current_value->'scanned_at',
     'rules',coalesce((SELECT payload::jsonb->'rules' FROM bot_runtime.candle_pattern_signals
      ORDER BY confirmed_at DESC,id LIMIT 1),'{"timeframes":["1h","4h"]}'::jsonb));
   ELSIF path='/api/assets' THEN$branch$);
  EXECUTE definition;
 END IF;
END $migration$;
COMMIT;
