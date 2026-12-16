BEGIN;
CREATE TABLE IF NOT EXISTS bot_runtime.main_demo_routes (
  symbol text PRIMARY KEY CHECK(symbol IN ('PF_WLFIUSD','PF_ICPUSD','PF_TAOUSD')),
  enabled boolean NOT NULL DEFAULT false, since_ms bigint NOT NULL DEFAULT 0,
  CHECK(NOT enabled OR since_ms>0)
);
INSERT INTO bot_runtime.main_demo_routes(symbol) VALUES
 ('PF_WLFIUSD'),('PF_ICPUSD'),('PF_TAOUSD') ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS bot_runtime.main_demo_state (
  symbol text PRIMARY KEY REFERENCES bot_runtime.main_demo_routes,
  since_ms bigint NOT NULL, cursor_ms bigint NOT NULL, watches jsonb NOT NULL
);
CREATE TABLE IF NOT EXISTS bot_runtime.main_demo_events (
  symbol text NOT NULL REFERENCES bot_runtime.main_demo_routes,
  since_ms bigint NOT NULL, close_ms bigint NOT NULL,
  direction text NOT NULL CHECK(direction IN ('bullish','bearish')),
  kind text NOT NULL CHECK(kind IN ('pin-bars','rsi')),
  parents jsonb NOT NULL, PRIMARY KEY(symbol,close_ms,direction)
);
REVOKE ALL ON bot_runtime.main_demo_routes,bot_runtime.main_demo_state,bot_runtime.main_demo_events FROM PUBLIC;
GRANT SELECT ON bot_runtime.main_demo_routes TO trading_worker;
GRANT SELECT, INSERT, UPDATE ON bot_runtime.main_demo_state TO trading_worker;
GRANT SELECT, INSERT ON bot_runtime.main_demo_events TO trading_worker;
COMMIT;
