BEGIN;
CREATE TABLE IF NOT EXISTS bot_runtime.report_digests (
 id text PRIMARY KEY, runs text[] NOT NULL, pending text[] NOT NULL,
 created double precision NOT NULL, published boolean NOT NULL DEFAULT false,
 telegram boolean NOT NULL DEFAULT false, emailed text[] NOT NULL DEFAULT '{}',
 finished boolean NOT NULL DEFAULT false, retry double precision NOT NULL DEFAULT 0
);
REVOKE ALL ON bot_runtime.report_digests FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, UPDATE, DELETE ON bot_runtime.report_digests TO trading_worker;
COMMIT;
