-- Compact, uncached Colmex UI reads. Request validation and writes stay intact.
BEGIN;
SET LOCAL lock_timeout='3s';
SET LOCAL statement_timeout='60s';
DO $$
DECLARE target record; definition text; updated integer:=0;
 anchor text:=$a$  RETURN jsonb_build_object('revision',coalesce(own.revision,0),'symbols',coalesce(own.symbols,'[]'),$a$;
 coverage text:=$a$'coverage',coalesce((SELECT payload::jsonb->'coverage' FROM bot_runtime.scanner_status WHERE id=1),'[]'),$a$;
BEGIN
 FOR target IN SELECT p.oid FROM pg_proc p JOIN pg_namespace n ON n.oid=p.pronamespace
 WHERE n.nspname='public' AND p.proname LIKE 'dashboard_api%'
 AND position('pg_advisory_xact_lock(714269024)' IN p.prosrc)>0 LOOP
  definition:=pg_get_functiondef(target.oid);
  IF position('-- compact Colmex UI read' IN definition)=0 THEN
   IF position(anchor IN definition)=0 OR position(coverage IN definition)=0 THEN
    RAISE EXCEPTION 'Colmex read dispatcher anchor missing';END IF;
   definition:=replace(definition,anchor,$b$  -- compact Colmex UI read: keep full feed until all write checks finish.
  IF input='{}' AND split_part(operation,'?',2)='view=requests' AND feed IS NOT NULL THEN
   feed:=jsonb_build_object('status',feed->'status','updated_at',feed->'updated_at','reason',feed->'reason',
    'owner_disabled_symbols',feed->'owner_disabled_symbols',
    'terminal',jsonb_build_object('assets',coalesce((SELECT jsonb_agg(jsonb_build_object('symbol',a->'symbol','status',a->'status')) FROM jsonb_array_elements(feed->'terminal'->'assets') a),'[]')),
    'catalogue',coalesce((SELECT jsonb_agg(jsonb_build_object('symbol',c->'symbol','export_supported',true,'forex',true))
     FROM jsonb_array_elements(feed->'catalogue') c WHERE c->'export_supported'='true' AND c->'forex'='true'),'[]'));
  END IF;
$b$||anchor);
   definition:=replace(definition,coverage,$b$'coverage',CASE WHEN input='{}' AND split_part(operation,'?',2)='view=requests' THEN
     coalesce((SELECT jsonb_agg(r) FROM bot_runtime.scanner_status s CROSS JOIN LATERAL jsonb_array_elements(s.payload::jsonb->'coverage') r WHERE s.id=1 AND r->>'provider'='colmex'),'[]')
    ELSE coalesce((SELECT payload::jsonb->'coverage' FROM bot_runtime.scanner_status WHERE id=1),'[]') END,$b$);
   EXECUTE definition;
  END IF;
  updated:=updated+1;
 END LOOP;
 IF updated<>1 THEN RAISE EXCEPTION 'Expected exactly one Colmex dispatcher, found %',updated;END IF;
END $$;
COMMIT;
