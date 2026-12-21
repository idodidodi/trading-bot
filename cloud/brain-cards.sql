-- Separate opt-in integration. Requires numeric scoring. No changes to the outbox.
BEGIN;
CREATE SCHEMA IF NOT EXISTS brain_cards;
REVOKE ALL ON SCHEMA brain_cards FROM PUBLIC;
CREATE TABLE IF NOT EXISTS brain_cards.profiles(
 bot text NOT NULL, actor bigint NOT NULL CHECK(actor>0), enabled boolean NOT NULL DEFAULT false,
 PRIMARY KEY(bot,actor));
CREATE TABLE IF NOT EXISTS brain_cards.cards(
 id text PRIMARY KEY, bot text NOT NULL, chat text NOT NULL, personal bigint,
 signal_id text NOT NULL, delivery text NOT NULL, attempt text NOT NULL,
 rule_version text, shown integer CHECK(shown BETWEEN 1 AND 10), created timestamptz NOT NULL DEFAULT clock_timestamp(),
 UNIQUE(delivery,attempt));
CREATE TABLE IF NOT EXISTS brain_cards.clicks(
 seq bigint GENERATED ALWAYS AS IDENTITY, bot text NOT NULL, callback text NOT NULL,
 card text NOT NULL REFERENCES brain_cards.cards, actor bigint NOT NULL, message bigint NOT NULL,
 choice smallint NOT NULL CHECK(choice IN (-1,1)), clicked timestamptz NOT NULL DEFAULT clock_timestamp(),
 PRIMARY KEY(bot,callback));
-- The delivery receipt commits after the Bot API response. Early clicks are inert
-- until this exact attempt and message bind. A retry cannot claim an older click.
CREATE OR REPLACE VIEW brain_cards.vote_changes AS
 WITH history AS (
 SELECT c.bot,x.actor,c.signal_id,x.choice,c.shown,c.rule_version,x.clicked,c.id AS card,
        x.seq,lag(x.choice) OVER (PARTITION BY c.bot,x.actor,c.signal_id ORDER BY x.seq) AS previous
 FROM brain_cards.clicks x JOIN brain_cards.cards c ON c.id=x.card AND c.bot=x.bot
 JOIN bot_runtime.telegram_delivery d ON d.id=c.delivery AND d.owner=c.attempt
   AND d.accepted=1 AND d.message_id=x.message
 WHERE c.personal IS NULL OR c.personal=x.actor)
 SELECT * FROM history WHERE previous IS DISTINCT FROM choice;
CREATE OR REPLACE VIEW brain_cards.current_votes AS
 SELECT DISTINCT ON (bot,actor,signal_id) * FROM brain_cards.vote_changes
 ORDER BY bot,actor,signal_id,seq DESC;

CREATE TABLE IF NOT EXISTS brain_cards.daily (
 bot text NOT NULL, actor bigint NOT NULL, day date NOT NULL, report jsonb NOT NULL,
 PRIMARY KEY(bot,actor,day));
CREATE OR REPLACE VIEW brain_cards.reviewers AS
 SELECT bot,actor FROM brain_cards.profiles WHERE enabled;

CREATE OR REPLACE FUNCTION brain_cards.machine(sid text) RETURNS jsonb
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
 SELECT jsonb_build_object('score',score,'version',policy->>'version') FROM brain_numeric.decisions WHERE signal_id=sid
$$;
REVOKE ALL ON FUNCTION brain_cards.machine(text) FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA brain_cards FROM PUBLIC,anon,authenticated;
GRANT USAGE ON SCHEMA brain_cards TO trading_worker;
GRANT EXECUTE ON FUNCTION brain_cards.machine(text) TO trading_worker;
GRANT SELECT ON brain_cards.profiles TO trading_worker;
GRANT SELECT,INSERT ON brain_cards.cards,brain_cards.clicks TO trading_worker;
COMMIT;
