-- Extend the existing provider validator without changing authorization or grants.
-- Apply to the authoritative Linux database after kraken-intraday.sql.
begin;
do $migration$
declare definition text; old_month text; new_month text; old_pair text; new_pair text;
begin
 definition:=pg_get_functiondef('public.dashboard_validate_provider_asset(jsonb)'::regprocedure);
 old_month:=$old$if frame='monthly' then raise exception 'Kraken has no calendar-month candles';end if;$old$;
 new_month:=$new$if frame='monthly' and asset->>'symbol' is distinct from 'PF_NEARUSD' then raise exception 'Kraken has no calendar-month candles';end if;$new$;
 old_pair:=$old$if coalesce(asset->>'symbol','') !~ '^[A-Z0-9]+/[A-Z0-9]+$' then raise exception 'Kraken requires an exact BASE/QUOTE pair';end if;$old$;
 new_pair:=$new$if coalesce(asset->>'symbol','') !~ '^[A-Z0-9]+/[A-Z0-9]+$' and asset->>'symbol' is distinct from 'PF_NEARUSD' then raise exception 'Kraken requires an exact BASE/QUOTE pair or PF_NEARUSD perpetual';end if;$new$;
 if position(new_month in definition)>0 and position(new_pair in definition)>0 then return;end if;
 if position(old_month in definition)=0 or position(old_pair in definition)=0 then
  raise exception 'Unexpected provider validator; Kraken futures migration not applied';
 end if;
 definition:=replace(replace(definition,old_month,new_month),old_pair,new_pair);
 execute definition;
end $migration$;
commit;
