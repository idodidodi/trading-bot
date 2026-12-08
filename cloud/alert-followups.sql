-- Apply to existing Linux PostgreSQL after postgres-worker-role.sql.
-- Activation is a separate, explicitly approved production step.
BEGIN;
CREATE TABLE IF NOT EXISTS bot_runtime.alert_followup_routes (
 kind text PRIMARY KEY CHECK(kind IN ('pin-bars','rsi')),
 chat text NOT NULL CHECK(chat ~ '^-[1-9][0-9]*$'),
 enabled boolean NOT NULL DEFAULT false,
 enrolled_at bigint NOT NULL DEFAULT (extract(epoch from clock_timestamp())*1000)::bigint
);
INSERT INTO bot_runtime.alert_followup_routes(kind,chat) VALUES
 ('pin-bars','-5446773708'),('rsi','-5110493015') ON CONFLICT DO NOTHING;
CREATE TABLE IF NOT EXISTS bot_runtime.alert_followup_tracks (
 id text PRIMARY KEY, kind text NOT NULL REFERENCES bot_runtime.alert_followup_routes(kind),
 source text NOT NULL, direction text NOT NULL CHECK(direction IN ('bullish','bearish')),
 payload jsonb NOT NULL, chat text NOT NULL,
 status text NOT NULL DEFAULT 'active' CHECK(status IN ('active','cancelled','triggered')),
 cursor_at bigint NOT NULL, next_check bigint NOT NULL DEFAULT 0,
 reason text, event text
);
CREATE INDEX IF NOT EXISTS alert_followup_active
 ON bot_runtime.alert_followup_tracks(next_check,source) WHERE status='active';
REVOKE ALL ON bot_runtime.alert_followup_routes,bot_runtime.alert_followup_tracks FROM PUBLIC,anon,authenticated;
GRANT SELECT ON bot_runtime.alert_followup_routes TO trading_worker;
GRANT SELECT,INSERT,UPDATE,DELETE ON bot_runtime.alert_followup_tracks TO trading_worker;
COMMIT;
