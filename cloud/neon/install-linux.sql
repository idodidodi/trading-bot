-- Administrator only after backup and preflight. No service restarts here.
\set ON_ERROR_STOP on
BEGIN;
SET LOCAL lock_timeout='2s';
DO $$BEGIN
 IF current_database()<>'trading_runtime' OR NOT EXISTS (
  SELECT FROM bot_runtime.runtime_control WHERE enabled AND id=1
 ) THEN RAISE EXCEPTION 'Expected active trading runtime'; END IF;
END$$;
\ir display.sql
\ir local.sql
COMMIT;
