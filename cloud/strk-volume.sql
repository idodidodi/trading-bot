BEGIN;
CREATE TABLE IF NOT EXISTS bot_runtime.strk_volume_signals (
    id text PRIMARY KEY,
    payload jsonb NOT NULL,
    status text NOT NULL CHECK (status IN ('sending','sent','dry-run','skipped')),
    created_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (id = 'strk-volume-v1:' || (payload->>'hour_start'))
);
REVOKE ALL ON bot_runtime.strk_volume_signals FROM PUBLIC;
GRANT SELECT, INSERT, UPDATE (status) ON bot_runtime.strk_volume_signals TO trading_worker;
COMMIT;
