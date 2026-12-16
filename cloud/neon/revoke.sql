-- Neon admin only. Run with psql -v user_id=<application UUID>. Cloud first.
\set ON_ERROR_STOP on
BEGIN;
SELECT rev FROM api_private.head WHERE id=1 FOR UPDATE;
INSERT INTO api_private.settings_revocations(user_id) VALUES (:'user_id'::uuid)
 ON CONFLICT DO NOTHING;
COMMIT;
