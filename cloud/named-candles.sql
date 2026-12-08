-- Additive storage only. Existing strategy state, rules and routes are untouched.
BEGIN;
CREATE TABLE IF NOT EXISTS bot_runtime.named_candle_state (
 feed text, timeframe text, last_end bigint, PRIMARY KEY(feed,timeframe));
CREATE TABLE IF NOT EXISTS bot_runtime.named_candle_signals (
 id text PRIMARY KEY, confirmed_at bigint, payload text NOT NULL);
CREATE INDEX IF NOT EXISTS named_candle_confirmed
 ON bot_runtime.named_candle_signals(confirmed_at DESC,id);
REVOKE ALL ON bot_runtime.named_candle_state,bot_runtime.named_candle_signals
 FROM PUBLIC,anon,authenticated;
GRANT SELECT,INSERT,UPDATE,DELETE
 ON bot_runtime.named_candle_state,bot_runtime.named_candle_signals TO trading_worker;
COMMIT;
