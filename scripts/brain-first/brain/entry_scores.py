"""Read committed decisions only. Never use displayed or provisional scores."""
import json
import sys
import psycopg


def decisions(db, request):
    if request.get('strategy') == 'strk-volume-v1':
        # The standalone volume scanner has a separate ledger, outside signal_events.
        from brain.numeric import rate, CANDIDATE_POLICY, RULE_VERSION
        row = db.execute("""SELECT id FROM bot_runtime.strk_volume_signals
            WHERE id=%s AND status='sent' AND payload->>'strategy'='strk-volume-v1'
            AND payload->>'side'='long' AND payload->>'source'='PF_STRKUSD'
            AND (payload->>'expires_at')::bigint>extract(epoch from clock_timestamp())""",
                         (request['id'],)).fetchone()
        if not row:
            return []
        score, _ = rate(request['strategy'], 'bullish', None, None, CANDIDATE_POLICY)
        return [dict(id=row[0], score=score, version=RULE_VERSION)]
    results = []
    # The follow-up watch owns the price limits. A later structural RSI
    # invalidation does not revoke the original detection's committed score.
    # Check both ledgers because the Brain can lag behind the event stream.
    for parent in request['parents']:
        rows = db.execute("""
            SELECT d.signal_id,d.score,d.policy->>'version',
              EXISTS (
                SELECT FROM brain_numeric.invalidations i
                WHERE i.signal_id=d.signal_id AND NOT EXISTS (
                  SELECT FROM bot_runtime.signal_events cause
                  WHERE d.strategy='rsi' AND cause.cursor=i.event_cursor
                    AND cause.signal_id=d.signal_id AND cause.cursor>d.event_cursor
                    AND cause.payload->>'origin'='live' AND cause.payload->>'kind'='invalidated'
                    AND cause.payload#>>'{evidence,lifecycle}'='pivot_invalidated'))
            FROM brain_numeric.decisions d
            JOIN bot_runtime.signal_events e ON e.cursor=d.event_cursor AND e.signal_id=d.signal_id
            WHERE d.feed=%s AND d.direction=%s AND d.strategy=%s AND d.timeframe=%s
              AND d.occurred_at=%s AND e.payload->>'origin'='live' AND e.payload->>'kind'='detected'
              AND (e.payload->'evidence'->>%s)::numeric=%s::numeric
              AND NOT EXISTS (SELECT 1 FROM bot_runtime.signal_events later
                 WHERE later.signal_id=d.signal_id AND later.cursor>d.event_cursor
                 AND later.payload->>'origin'='live' AND later.payload->>'kind'='invalidated'
                 AND (d.strategy<>'rsi' OR later.payload#>>'{evidence,lifecycle}'
                      IS DISTINCT FROM 'pivot_invalidated'))
            ORDER BY d.signal_id LIMIT 17""", (request['feed'], request['direction'], parent['kind'], parent['frame'],
                         parent['at'], 'price2' if parent['kind']=='rsi' else 'close',
                         str(parent['price']))).fetchall()
        # Different first pivots can confirm the same RSI parent. Require all
        # matches to be valid under one policy before taking the lowest score.
        if not rows or len(rows)>16 or (len(rows)>1 and parent['kind']!='rsi'):
            return []
        version = rows[0][2]
        if not isinstance(version, str) or not version or version.startswith('pending'):
            return []
        if any(not key or invalid or policy != version or type(value) is not int
               or not 1 <= value <= 10 for key, value, policy, invalid in rows):
            return []
        sid, score, _, _ = min(rows, key=lambda row: row[1])
        decision=dict(id=sid, score=score, version=version)
        if len(rows)>1:
            decision.update(matchedIds=[r[0] for r in rows],
                            matchedScores=[r[1] for r in rows],
                            review='multiple-rsi-matches')
        results.append(decision)
    return results
