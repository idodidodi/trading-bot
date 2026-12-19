-- Optional Clerk dashboard extension. Install after the shadow Brain and dashboard.
BEGIN;
CREATE INDEX IF NOT EXISTS brain_recent_active
    ON brain.signals(occurred_at DESC,signal_id) WHERE active;
CREATE TABLE IF NOT EXISTS brain.displays (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    installation uuid NOT NULL,
    viewer uuid NOT NULL,
    signal_id text NOT NULL,
    shown_at timestamptz NOT NULL DEFAULT now(),
    version text NOT NULL,
    evidence jsonb NOT NULL,
    UNIQUE (installation, viewer, signal_id)
);
CREATE TABLE IF NOT EXISTS brain.votes (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    display_id uuid NOT NULL REFERENCES brain.displays(id) ON DELETE CASCADE,
    choice text NOT NULL CHECK (choice IN ('good','bad','clear')),
    note text NOT NULL CHECK (length(note)<=500),
    voted_at timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS vote_latest ON brain.votes(display_id,id DESC);
CREATE TABLE IF NOT EXISTS brain.reviews (
    installation uuid NOT NULL,
    viewer uuid NOT NULL,
    week_end date NOT NULL,
    report jsonb NOT NULL,
    PRIMARY KEY (installation, viewer, week_end)
);
REVOKE ALL ON brain.displays, brain.votes, brain.reviews FROM PUBLIC,anon,authenticated;

-- The reviewer never needs access to free-text notes, tokens or account settings.
CREATE OR REPLACE VIEW brain.review_input AS
SELECT d.installation,d.viewer,d.signal_id,d.shown_at,d.version,d.evidence,
       s.active,v.id,v.choice,v.voted_at
FROM brain.displays d LEFT JOIN brain.signals s USING(signal_id)
JOIN brain.votes v ON v.display_id=d.id
UNION ALL
SELECT d.installation,d.viewer,d.signal_id,d.shown_at,d.version,d.evidence,
       s.active,0::bigint,NULL::text,NULL::timestamptz
FROM brain.displays d LEFT JOIN brain.signals s USING(signal_id);
REVOKE ALL ON brain.review_input FROM PUBLIC,anon,authenticated;

DO $$BEGIN
 IF to_regprocedure('public.dashboard_api_before_brain(uuid,text,jsonb)') IS NULL THEN
    ALTER FUNCTION public.dashboard_api(uuid,text,jsonb) RENAME TO dashboard_api_before_brain;
 END IF;
END $$;
CREATE OR REPLACE FUNCTION public.dashboard_api(installation uuid,operation text,input jsonb DEFAULT '{}')
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE
    who uuid;
    target uuid;
    item jsonb;
    cards jsonb := '[]';
    saved brain.displays;
    latest brain.votes;
    report jsonb;
BEGIN
    IF operation IS DISTINCT FROM '/api/brain-feedback' THEN
        RETURN public.dashboard_api_before_brain(installation,operation,input);
    END IF;
    who := auth.uid();
    IF who IS NULL OR installation IS NULL OR public.dashboard_can_view(installation) IS NOT TRUE
        OR installation IS DISTINCT FROM (SELECT r.installation FROM bot_runtime.runtime_control r WHERE r.id=1 AND r.enabled)
    THEN RAISE EXCEPTION 'Not authorized'; END IF;

    IF input->>'action'='vote' THEN
        target := (input->>'display')::uuid;
        SELECT * INTO saved FROM brain.displays d WHERE d.id=target
            AND d.viewer=who AND d.installation=$1 FOR UPDATE;
        IF NOT FOUND THEN RAISE EXCEPTION 'Unknown display'; END IF;
        SELECT * INTO latest FROM brain.votes v WHERE v.display_id=target ORDER BY v.id DESC LIMIT 1;
        IF coalesce(latest.id,0) IS DISTINCT FROM (input->>'revision')::bigint
        THEN RAISE EXCEPTION 'Vote changed, reload'; END IF;
        INSERT INTO brain.votes(display_id,choice,note)
        VALUES (target,input->>'choice',CASE WHEN input->>'choice'='clear' THEN ''
            ELSE coalesce(input->>'note','') END) RETURNING * INTO latest;
        RETURN jsonb_build_object('revision',latest.id::text,'choice',latest.choice,'note',latest.note);
    END IF;
    IF input->>'action' IS DISTINCT FROM 'list' THEN RAISE EXCEPTION 'Invalid action'; END IF;

    -- Freeze the first card served, even if a parent later disappears.
    FOR item IN SELECT to_jsonb(r) FROM brain.ratings r
        ORDER BY r.occurred_at DESC,r.signal_id LIMIT 25
    LOOP
        INSERT INTO brain.displays(installation,viewer,signal_id,version,evidence)
            VALUES ($1,who,item->>'signal_id','shadow-momentum-v1',item)
            ON CONFLICT DO NOTHING;
        SELECT * INTO STRICT saved FROM brain.displays d WHERE d.installation=$1
            AND d.viewer=who AND d.signal_id=item->>'signal_id';
        SELECT * INTO latest FROM brain.votes v WHERE v.display_id=saved.id ORDER BY v.id DESC LIMIT 1;
        cards := cards || jsonb_build_object('display',saved.id,'shown',saved.shown_at,
            'rating',saved.evidence,'revision',coalesce(latest.id,0)::text,
            'choice',latest.choice,'note',coalesce(latest.note,''));
    END LOOP;
    SELECT jsonb_build_object('end',r.week_end,'summary',r.report) INTO report
        FROM brain.reviews r WHERE r.installation=$1 AND r.viewer=who ORDER BY r.week_end DESC LIMIT 1;
    RETURN jsonb_build_object('cards',cards,'review',report);
END $$;
REVOKE ALL ON FUNCTION public.dashboard_api_before_brain(uuid,text,jsonb) FROM PUBLIC,anon,authenticated;
REVOKE ALL ON FUNCTION public.dashboard_api(uuid,text,jsonb) FROM PUBLIC,anon;
GRANT EXECUTE ON FUNCTION public.dashboard_api(uuid,text,jsonb) TO authenticated;
COMMIT;
