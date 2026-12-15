BEGIN;
CREATE TABLE IF NOT EXISTS bot_runtime.signal_volume (
    signal_table text NOT NULL,
    signal_id text NOT NULL,
    feed text NOT NULL,
    timeframe text NOT NULL,
    event_at bigint NOT NULL,
    version integer NOT NULL,
    origin text NOT NULL CHECK (origin IN ('observed','reconstructed','catchup')),
    attributes jsonb NOT NULL,
    recorded_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY (signal_table,signal_id,version)
);
CREATE INDEX IF NOT EXISTS signal_volume_feed_time
    ON bot_runtime.signal_volume(feed,timeframe,event_at);
REVOKE UPDATE, DELETE ON bot_runtime.signal_volume FROM trading_worker;
GRANT SELECT,INSERT ON bot_runtime.signal_volume TO trading_worker;
-- Queryable per-signal parameters, without modifying hashed finding payloads.
CREATE OR REPLACE VIEW bot_runtime.signal_volume_parameters AS
SELECT signal_table, signal_id, feed, timeframe, event_at, version, origin,
       (attributes #>> '{event,volume}')::double precision AS volume,
       (attributes #>> '{event,volume_avg_20}')::double precision AS volume_avg_20,
       (attributes #>> '{event,rvol_20}')::double precision AS rvol_20,
       (attributes #>> '{event,volume_percentile_100}')::integer AS volume_percentile_100,
       (attributes #>> '{event,volume_change_pct}')::double precision AS volume_change_pct,
       attributes #>> '{event,volume_type}' AS volume_type,
       attributes #>> '{event,volume_source}' AS volume_source,
       attributes #>> '{event,volume_status}' AS volume_status,
       attributes, recorded_at
FROM bot_runtime.signal_volume;
GRANT SELECT ON bot_runtime.signal_volume_parameters TO trading_worker;
COMMIT;
