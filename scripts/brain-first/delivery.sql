BEGIN;
CREATE SCHEMA brain_delivery;
REVOKE ALL ON SCHEMA brain_delivery FROM PUBLIC;
CREATE TABLE brain_delivery.approvals (
 id uuid PRIMARY KEY DEFAULT gen_random_uuid(), event_id text UNIQUE NOT NULL,
 channel text NOT NULL CHECK(channel IN ('group','direct','volume')),
 signal jsonb NOT NULL, scores jsonb NOT NULL, minimum int NOT NULL CHECK(minimum BETWEEN 1 AND 10),
 approved_at timestamptz NOT NULL DEFAULT clock_timestamp(), expires_ms bigint NOT NULL,
 received_at timestamptz, consumed_at timestamptz
);
CREATE TABLE brain_delivery.audit (
 at timestamptz NOT NULL DEFAULT clock_timestamp(), action text NOT NULL,
 reference text NOT NULL, detail jsonb NOT NULL
);
CREATE INDEX delivery_audit_time ON brain_delivery.audit(at);
CREATE TABLE brain_delivery.observations (
 signal_id text PRIMARY KEY, first_export timestamptz DEFAULT clock_timestamp(),
 received_at timestamptz
);
INSERT INTO brain_delivery.audit(action,reference,detail) VALUES ('installed','brain-numeric-v1','{}');
COMMIT;
