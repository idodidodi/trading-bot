-- Install once under a separate owner. No triggers, notifications or subscriptions.
BEGIN;
CREATE SCHEMA IF NOT EXISTS brain_numeric;
REVOKE ALL ON SCHEMA brain_numeric FROM PUBLIC,anon,authenticated,trading_worker;
CREATE TABLE IF NOT EXISTS brain_numeric.checkpoint (
    singleton boolean PRIMARY KEY CHECK(singleton),
    floor_cursor bigint NOT NULL,
    last_cursor bigint NOT NULL CHECK(last_cursor >= floor_cursor)
);
CREATE TABLE IF NOT EXISTS brain_numeric.decisions (
    signal_id text PRIMARY KEY,
    event_cursor bigint UNIQUE NOT NULL,
    feed text NOT NULL,
    direction text NOT NULL,
    strategy text NOT NULL CHECK(strategy IN ('pin-bars','rsi')),
    timeframe text NOT NULL,
    occurred_at bigint NOT NULL,
    score integer NOT NULL CHECK(score BETWEEN 1 AND 10),
    parent_id text REFERENCES brain_numeric.decisions,
    stage_status text NOT NULL,
    wyckoff jsonb,
    reason text NOT NULL,
    policy jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS numeric_pair ON brain_numeric.decisions
    (feed,direction,strategy,occurred_at DESC);
CREATE TABLE IF NOT EXISTS brain_numeric.invalidations (
    signal_id text PRIMARY KEY,
    event_cursor bigint NOT NULL
);
REVOKE ALL ON ALL TABLES IN SCHEMA brain_numeric FROM PUBLIC,anon,authenticated,trading_worker;
COMMIT;
