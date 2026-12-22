-- Install after brain-cards.sql. Only an administrator can bind the verified
-- installation, owner, bot and Telegram recipient. Never guess from row counts.
BEGIN;
CREATE TABLE IF NOT EXISTS brain_cards.review_owners(
 installation uuid PRIMARY KEY REFERENCES public.dashboard_installations(id) ON DELETE CASCADE,
 owner_id uuid NOT NULL, bot text NOT NULL, actor bigint NOT NULL, recipient_created timestamptz NOT NULL,
 UNIQUE(bot,actor), FOREIGN KEY(bot,actor) REFERENCES brain_cards.profiles(bot,actor));
REVOKE ALL ON brain_cards.review_owners FROM PUBLIC,anon,authenticated,trading_worker;

CREATE OR REPLACE FUNCTION public.brain_my_review(inst uuid) RETURNS jsonb
LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
 profile brain_cards.profiles;
 today date := (now() AT TIME ZONE 'Asia/Jerusalem')::date;
 first_day date;
BEGIN
 SELECT p.* INTO profile FROM brain_cards.review_owners b
 JOIN public.dashboard_installations i ON i.id=b.installation AND i.owner_id=b.owner_id
 JOIN public.telegram_recipients r ON r.installation=i.id AND r.user_id=i.owner_id
   AND r.telegram_user_id=b.actor AND r.created_at=b.recipient_created
 JOIN brain_cards.profiles p ON p.bot=b.bot AND p.actor=b.actor
 WHERE i.id=inst AND i.owner_id=auth.uid() AND p.enabled AND p.activated_at<=now()
   AND NOT EXISTS (SELECT 1 FROM public.telegram_recipients other
      WHERE other.installation=i.id AND other.telegram_user_id=b.actor AND other.user_id<>i.owner_id);
 IF NOT FOUND THEN RETURN NULL; END IF;
 first_day := (profile.activated_at AT TIME ZONE 'Asia/Jerusalem')::date;
 RETURN (
 WITH days AS (
   SELECT today-n AS day FROM generate_series(1,31) n
 ), reports AS (
   SELECT d.day,r.generated_at,
     CASE WHEN d.day>=first_day THEN r.report END AS data,
     CASE WHEN d.day<first_day THEN 'outside coverage'
          WHEN r.day IS NULL AND d.day=today-1 AND (now() AT TIME ZONE 'Asia/Jerusalem')::time<time '07:00'
            THEN 'pending'
          WHEN r.day IS NULL THEN 'missing'
          ELSE r.report->>'status' END AS status
   FROM days d LEFT JOIN brain_cards.daily r
     ON r.bot=profile.bot AND r.actor=profile.actor AND r.day=d.day
   WHERE d.day>=first_day OR r.day IS NOT NULL
 )
 SELECT jsonb_build_object('days',coalesce(jsonb_agg(jsonb_build_object(
   'day',day,'status',status,'generated',generated_at,'from',data->'from','until',data->'until',
   'partial',day=first_day AND (profile.activated_at AT TIME ZONE 'Asia/Jerusalem')::time<>time '00:00',
   'good',data->'good','bad',data->'bad','agreement',data->'agreement','neutral',data->'neutral',
   'pending',data->'pending','unscored',data->'unscored',
   'candidates',coalesce((SELECT jsonb_agg(jsonb_build_object(
     'signal',coalesce(concat_ws(' · ',n.feed,n.timeframe,n.strategy,n.direction),''),'reference',left(x->>'signal_id',12),
     'vote',x->'vote','shown',x->'shown','version',x->'rule_version','at',x->'at','review',x->'review'))
     FROM jsonb_array_elements(data->'candidates') x
     LEFT JOIN brain_numeric.decisions n ON n.signal_id=x->>'signal_id'),'[]'::jsonb)
 ) ORDER BY day DESC),'[]'::jsonb)) FROM reports);
END $$;
REVOKE ALL ON FUNCTION public.brain_my_review(uuid) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.brain_my_review(uuid) TO authenticated;
COMMIT;
