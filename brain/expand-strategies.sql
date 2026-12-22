-- Existing installations only. No cursor changes or historical rescore.
BEGIN;
SET LOCAL lock_timeout='3s';
ALTER TABLE brain_numeric.decisions DROP CONSTRAINT decisions_strategy_check,
    ADD CONSTRAINT decisions_strategy_check CHECK(length(strategy)>0);
COMMIT;
