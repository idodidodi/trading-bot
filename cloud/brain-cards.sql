-- Separate opt-in integration. Requires numeric scoring. No changes to the outbox.
BEGIN;
CREATE SCHEMA IF NOT EXISTS brain_cards;
REVOKE ALL ON SCHEMA brain_cards FROM PUBLIC;
CREATE TABLE IF NOT EXISTS brain_cards.profiles(
 bot text NOT NULL, actor bigint NOT NULL CHECK(actor>0), enabled boolean NOT NULL DEFAULT false,
 PRIMARY KEY(bot,actor));
-- Existing profiles need a verified start time. Never infer it from installation.
ALTER TABLE brain_cards.profiles ADD COLUMN IF NOT EXISTS activated_at timestamptz;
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
CREATE TABLE IF NOT EXISTS brain_cards.refresh_jobs(
 card text PRIMARY KEY REFERENCES brain_cards.cards, control text NOT NULL, snapshot jsonb,
 attempts integer NOT NULL DEFAULT 0, due timestamptz NOT NULL DEFAULT clock_timestamp()+interval '2 seconds',
 expires timestamptz NOT NULL DEFAULT clock_timestamp()+interval '10 minutes',
 result text NOT NULL DEFAULT 'queued', finished timestamptz);
CREATE INDEX IF NOT EXISTS brain_refresh_due ON brain_cards.refresh_jobs(due) WHERE finished IS NULL;
-- One immutable late presentation per base card. An intent is not proof of display.
CREATE TABLE IF NOT EXISTS brain_cards.revisions(
 id text PRIMARY KEY, card text UNIQUE NOT NULL REFERENCES brain_cards.cards,
 shown int NOT NULL CHECK(shown BETWEEN 1 AND 10), rule_version text NOT NULL,
 created timestamptz NOT NULL DEFAULT clock_timestamp(), UNIQUE(id,card));
ALTER TABLE brain_cards.clicks ADD COLUMN IF NOT EXISTS revision text;
DO $$ BEGIN
 ALTER TABLE brain_cards.clicks ADD CONSTRAINT click_revision_card
 FOREIGN KEY(revision,card) REFERENCES brain_cards.revisions(id,card);
EXCEPTION WHEN duplicate_object THEN NULL;
END $$;
-- The delivery receipt commits after the Bot API response. Early clicks are inert
-- until this exact attempt and message bind. A retry cannot claim an older click.
CREATE OR REPLACE VIEW brain_cards.vote_changes AS
 WITH history AS (
 SELECT c.bot,x.actor,c.signal_id,x.choice,coalesce(r.shown,c.shown) AS shown,
        coalesce(r.rule_version,c.rule_version) AS rule_version,x.clicked,c.id AS card,
        x.seq,lag(x.choice) OVER events AS previous
 FROM brain_cards.clicks x JOIN brain_cards.cards c ON c.id=x.card AND c.bot=x.bot
 LEFT JOIN brain_cards.revisions r ON r.id=x.revision AND r.card=c.id
 JOIN bot_runtime.telegram_delivery d ON d.id=c.delivery AND d.owner=c.attempt
   AND d.accepted=1 AND d.message_id=x.message
 WHERE c.personal IS NULL OR c.personal=x.actor
 WINDOW events AS (PARTITION BY c.bot,x.actor,c.signal_id ORDER BY x.seq)),
 -- Start a new judgment only on a flip. Within it, keep the first click
 -- and each new scored context. An Unscored copy cannot erase evidence.
 runs AS (
 SELECT *,count(*) FILTER (WHERE previous IS DISTINCT FROM choice)
    OVER (PARTITION BY bot,actor,signal_id ORDER BY seq) AS run_id FROM history),
 evidence AS (
 SELECT *,lag(shown) OVER events AS prior_score, lag(rule_version) OVER events AS prior_version
 FROM runs WHERE (shown IS NOT NULL AND rule_version IS DISTINCT FROM 'pending-5-v1')
    OR previous IS DISTINCT FROM choice
 WINDOW events AS (PARTITION BY bot,actor,signal_id,run_id ORDER BY seq))
 SELECT bot,actor,signal_id,choice,shown,rule_version,clicked,card,seq,previous
 FROM evidence WHERE previous IS DISTINCT FROM choice OR shown IS DISTINCT FROM prior_score
    OR rule_version IS DISTINCT FROM prior_version;
CREATE OR REPLACE VIEW brain_cards.current_votes AS
 SELECT DISTINCT ON (bot,actor,signal_id) * FROM brain_cards.vote_changes
 ORDER BY bot,actor,signal_id,seq DESC;

CREATE TABLE IF NOT EXISTS brain_cards.daily (
 bot text NOT NULL, actor bigint NOT NULL, day date NOT NULL, report jsonb NOT NULL,
 PRIMARY KEY(bot,actor,day));
ALTER TABLE brain_cards.daily ADD COLUMN IF NOT EXISTS generated_at timestamptz;
ALTER TABLE brain_cards.daily ALTER COLUMN generated_at SET DEFAULT clock_timestamp();
CREATE OR REPLACE VIEW brain_cards.reviewers AS
 SELECT p.bot,p.actor,p.activated_at,
    ARRAY(SELECT day FROM brain_cards.daily r WHERE r.bot=p.bot AND r.actor=p.actor) AS reviewed,
    ARRAY(SELECT DISTINCT (c.created AT TIME ZONE 'Asia/Jerusalem')::date
          FROM brain_cards.cards c JOIN bot_runtime.telegram_delivery d
            ON d.id=c.delivery AND d.owner=c.attempt AND d.accepted=1 AND d.message_id>0
          WHERE c.bot=p.bot AND (c.personal IS NULL OR c.personal=p.actor)
            AND c.created>=p.activated_at) AS card_days
 FROM brain_cards.profiles p WHERE p.enabled;

CREATE OR REPLACE FUNCTION brain_cards.machine(sid text) RETURNS jsonb
 LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
 SELECT jsonb_build_object('score',score,'version',policy->>'version') FROM brain_numeric.decisions WHERE signal_id=sid
$$;
REVOKE ALL ON FUNCTION brain_cards.machine(text) FROM PUBLIC;
REVOKE ALL ON ALL TABLES IN SCHEMA brain_cards FROM PUBLIC,anon,authenticated;
GRANT USAGE ON SCHEMA brain_cards TO trading_worker;
GRANT EXECUTE ON FUNCTION brain_cards.machine(text) TO trading_worker;
GRANT SELECT,INSERT,UPDATE ON brain_cards.refresh_jobs TO trading_worker;
GRANT SELECT ON brain_cards.profiles TO trading_worker;
GRANT SELECT,INSERT ON brain_cards.cards,brain_cards.clicks,brain_cards.revisions TO trading_worker;
COMMIT;
