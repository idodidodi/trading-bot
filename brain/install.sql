BEGIN;
CREATE SCHEMA IF NOT EXISTS brain;
REVOKE ALL ON SCHEMA brain FROM PUBLIC;

-- The producer's transactional clock establishes commit order. Only the
-- checkpoint is needed for unscored events, which remain in signal_events.
CREATE TABLE IF NOT EXISTS brain.checkpoint (
    singleton boolean PRIMARY KEY CHECK (singleton),
    last_cursor bigint NOT NULL
);
INSERT INTO brain.checkpoint VALUES (true, 0) ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS brain.signals (
    signal_id text PRIMARY KEY,
    last_cursor bigint NOT NULL,
    source text NOT NULL,
    direction text NOT NULL,
    strategy text NOT NULL,
    timeframe text NOT NULL,
    occurred_at bigint NOT NULL,
    active boolean NOT NULL
);
CREATE INDEX IF NOT EXISTS brain_pair_lookup
    ON brain.signals(source, direction, strategy, occurred_at DESC) WHERE active;

-- Keep the original view column order compatible with existing installations.
CREATE TABLE IF NOT EXISTS brain.pin_momentum (
    signal_id text PRIMARY KEY REFERENCES brain.signals ON DELETE CASCADE,
    trend text NOT NULL CHECK (trend IN ('bullish','bearish','neutral','unknown'))
);

-- Derive current ratings so a late parent or invalidation also changes
-- downstream matches. The later signal owns the rating in either sequence.
CREATE OR REPLACE VIEW brain.ratings AS
SELECT s.*, parent.signal_id AS parent_id, parent.timeframe AS parent_timeframe,
       CASE WHEN parent.signal_id IS NULL THEN 2 ELSE 4 END
           - CASE WHEN m.trend <> s.direction AND m.trend IN ('bullish','bearish')
                  THEN 1 ELSE 0 END AS stars,
       CASE WHEN parent.signal_id IS NULL THEN s.strategy
            ELSE parent.strategy || ' -> ' || s.strategy END
           || CASE WHEN m.trend <> s.direction AND m.trend IN ('bullish','bearish')
                   THEN ' (-1 against ' || m.trend || ' momentum)' ELSE '' END AS reason,
       m.trend AS prior_momentum
FROM brain.signals s
LEFT JOIN brain.pin_momentum m ON s.strategy = 'pin-bars' AND m.signal_id = s.signal_id
LEFT JOIN LATERAL (
    SELECT p.signal_id, p.timeframe, p.strategy
    FROM brain.signals p
    WHERE p.active AND p.source = s.source AND p.direction = s.direction
      AND p.strategy = CASE WHEN s.strategy = 'rsi' THEN 'pin-bars' ELSE 'rsi' END
      AND p.occurred_at >= s.occurred_at - 3600000 AND p.occurred_at < s.occurred_at
    ORDER BY p.occurred_at DESC, p.signal_id LIMIT 1
) parent ON true
WHERE s.active;

-- No account data or event contents on the notification channel.
CREATE OR REPLACE FUNCTION brain.wake() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    PERFORM pg_catalog.pg_notify('brain_signal_ready', '');
    RETURN NULL;
END;
$$;
CREATE OR REPLACE TRIGGER brain_signal_ready AFTER INSERT ON bot_runtime.signal_events
    FOR EACH STATEMENT EXECUTE FUNCTION brain.wake();
COMMIT;
