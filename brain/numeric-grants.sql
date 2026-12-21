-- Requires a new, dedicated, unprivileged login without inherited memberships.
BEGIN;
GRANT USAGE ON SCHEMA bot_runtime,brain_numeric TO brain_numeric_worker;
GRANT SELECT ON bot_runtime.signal_events,bot_runtime.signal_stream_clock,
    bot_runtime.pin_bar_signals TO brain_numeric_worker;
GRANT SELECT,INSERT ON brain_numeric.decisions,brain_numeric.invalidations,
    brain_numeric.checkpoint TO brain_numeric_worker;
GRANT UPDATE(last_cursor) ON brain_numeric.checkpoint TO brain_numeric_worker;
COMMIT;
