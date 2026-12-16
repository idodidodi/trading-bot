CREATE TABLE public.dashboard_display (
 installation uuid NOT NULL REFERENCES public.dashboard_installations(id),
 user_id uuid NOT NULL REFERENCES auth.users(id),
 revision bigint NOT NULL CHECK(revision>0),
 compact boolean NOT NULL DEFAULT false,
 PRIMARY KEY(installation,user_id)
);
REVOKE ALL ON public.dashboard_display FROM PUBLIC;
ALTER TABLE public.dashboard_display ENABLE ROW LEVEL SECURITY;
CREATE FUNCTION public.display_settings(inst uuid, op text, body jsonb)
RETURNS jsonb LANGUAGE plpgsql SECURITY DEFINER SET search_path=pg_catalog AS $$
DECLARE pref public.dashboard_display;
BEGIN
 IF auth.uid() IS NULL OR NOT public.dashboard_can_view(inst) OR op<>'/api/display' THEN
  RAISE insufficient_privilege;
 END IF;
 SELECT * INTO pref FROM public.dashboard_display WHERE installation=inst AND user_id=auth.uid();
 IF body<>'{}' THEN
  IF body-ARRAY['revision','compact']<>'{}' OR jsonb_typeof(body->'compact') IS DISTINCT FROM 'boolean'
     OR body->'revision' IS DISTINCT FROM to_jsonb(coalesce(pref.revision,0)) THEN
   RAISE EXCEPTION 'Invalid display settings or stale revision';
  END IF;
  INSERT INTO public.dashboard_display VALUES(inst,auth.uid(),coalesce(pref.revision,0)+1,(body->>'compact')::boolean)
   ON CONFLICT(installation,user_id) DO UPDATE SET revision=excluded.revision,compact=excluded.compact
   RETURNING * INTO pref;
 END IF;
 RETURN jsonb_build_object('revision',coalesce(pref.revision,0),'compact',coalesce(pref.compact,false));
END $$;
REVOKE ALL ON FUNCTION public.display_settings(uuid,text,jsonb) FROM PUBLIC;
