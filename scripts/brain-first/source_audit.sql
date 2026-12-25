-- Run with psql -X -v ON_ERROR_STOP=1 -v day=1 (then 2, 3, 4).
BEGIN READ ONLY;
SET LOCAL TIME ZONE 'Asia/Jerusalem';
WITH start AS (
 SELECT min(at) + (:'day'::int-1)*interval '24 hours' AS first
 FROM brain_delivery.audit WHERE action='installed' AND :'day'::int BETWEEN 1 AND 4
)
SELECT first AS window_start, first+interval '24 hours' AS window_end,
       coalesce(first+interval '24 hours'<=now(),false) AS complete FROM start
\gset
SELECT :'window_start' AS window_start, :'window_end' AS window_end, :'complete' AS complete;
SELECT channel, event_id, id AS approval_id, approved_at, received_at, consumed_at,
       to_timestamp(expires_ms/1000.0) AS deadline, scores,
       (received_at<approved_at OR consumed_at<received_at OR
        (consumed_at IS NOT NULL AND received_at IS NULL) OR
        extract(epoch FROM consumed_at)*1000>expires_ms) IS TRUE AS invalid_sequence
FROM brain_delivery.approvals
WHERE tstzrange(:'window_start',:'window_end','[)') &&
      tstzrange(approved_at,coalesce(consumed_at,received_at,approved_at),'[]')
ORDER BY approved_at;
SELECT signal_id,first_export,received_at FROM brain_delivery.observations
WHERE first_export>=:'window_start' AND first_export<:'window_end'
   OR received_at>=:'window_start' AND received_at<:'window_end';
SELECT at,action,reference,detail FROM brain_delivery.audit
WHERE at>=:'window_start' AND at<:'window_end' AND action='rejected' ORDER BY at;
ROLLBACK;
