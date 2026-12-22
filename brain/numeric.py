"""Independent, forward-only numeric shadow scores. No signal or trading writes."""
import argparse
from dataclasses import asdict, dataclass
import hashlib
import json
import os
import time

import psycopg
from psycopg.types.json import Jsonb


@dataclass(frozen=True)
class Policy:
    window_ms: int | None = None
    pin_then_rsi: int = 0
    rsi_then_pin: int = 0
    opposing_stage: int = 0
    aligned_stage: int = 0

    def __post_init__(self):
        if any(type(n) is not int or n < 0 for n in
               (self.pin_then_rsi, self.rsi_then_pin, self.opposing_stage, self.aligned_stage)):
            raise ValueError('Expected nonnegative integer magnitudes')
        if self.window_ms is None:
            if self.pin_then_rsi or self.rsi_then_pin or self.opposing_stage or self.aligned_stage:
                raise ValueError('Standalone status requires an explicit pairing window')
        elif type(self.window_ms) is not int or self.window_ms <= 0:
            raise ValueError('Invalid window')


CANDIDATE_POLICY = Policy(window_ms=3_600_000, pin_then_rsi=1, rsi_then_pin=1, opposing_stage=1, aligned_stage=1)


RULE_VERSION = 'numeric-wyckoff-priority-v4'


def apply_stage(before, side, stage, policy):
    aligned = {'Markup': 'bullish', 'Markdown': 'bearish'}.get(stage)
    if not 4 <= before <= 6 or not aligned:
        return before, 'baseline'
    if side == aligned:
        return min(10, before + policy.aligned_stage), 'aligned Wyckoff stage'
    return max(1, before - policy.opposing_stage), 'opposing Wyckoff stage'


def rate(strategy, side, parent, stage, policy):
    if not isinstance(strategy, str) or not strategy or side not in ('bullish', 'bearish'):
        raise ValueError('Unsupported signal')
    if strategy not in ('rsi', 'pin-bars'):
        return 5, 'baseline'
    if strategy == 'pin-bars':
        adjusted = apply_stage(5, side, stage, policy)
        # A clear opposing stage overrides RSI. Keep the parent for audit.
        if adjusted[0] < 5 or parent is None:
            return adjusted
    if parent is not None:
        boost = policy.pin_then_rsi if strategy == 'rsi' else policy.rsi_then_pin
        return min(10, 5 + boost), 'pin-bars -> rsi' if strategy == 'rsi' else 'rsi -> pin-bars'
    return 5, 'baseline'


def frozen_stage(db, event):
    if event['strategy'] != 'pin-bars':
        return 'not_applicable', None
    evidence = event['evidence']
    if not evidence.get('symbol') or type(evidence.get('candle_at')) is not int:
        return 'missing', None
    # Same persistence identity as candle_strategy.scan, not the outbox hash.
    feed = f"{evidence['symbol']}@{event['instrument']['source']}@{event['strategy_version']}"
    identity = [feed, event['timeframe'], event['direction'], evidence['candle_at']]
    key = hashlib.sha256(json.dumps(identity).encode()).hexdigest()
    row = db.execute("""SELECT payload FROM bot_runtime.pin_bar_signals
                        WHERE id=%s AND confirmed_at=%s""", (key, event['occurred_at'])).fetchone()
    if not row:
        return 'missing', None
    try:
        original = json.loads(row[0])
    except (ValueError, TypeError):
        return 'invalid', None
    expected = dict(source=event['instrument']['source'], symbol=evidence['symbol'],
                    strategy='pin-bars', version=event['strategy_version'],
                    direction=event['direction'], timeframe=event['timeframe'],
                    confirmed_at=event['occurred_at'], candle_at=evidence['candle_at'])
    if not isinstance(original, dict) or any(original.get(k) != v for k, v in expected.items()):
        return 'mismatch', None
    value = original.get('wyckoff')
    if value is None:
        return 'missing', None
    if (not isinstance(value, dict) or value.get('estimated') is not True
            or value.get('as_of') != event['occurred_at']
            or value.get('stage') not in ('Markdown', 'Markup', 'Accumulation', 'Distribution', 'Unclear')):
        return 'invalid', None
    return 'saved', value


def apply(db, cursor, event, policy):
    if event['contract_version'] != 1 or event['cursor'] != cursor:
        raise ValueError(f'Unexpected contract or cursor at {cursor}')
    strategy = event['strategy']
    if event['origin'] != 'live':
        return
    sid = event['signal_id']
    if event['kind'] == 'invalidated':
        db.execute('INSERT INTO brain_numeric.invalidations VALUES (%s,%s) ON CONFLICT DO NOTHING',
                   (sid, cursor))
        return
    if event['kind'] == 'updated':
        return
    if event['kind'] != 'detected':
        raise ValueError(f'Unexpected lifecycle at {cursor}')
    if db.execute('SELECT 1 FROM brain_numeric.invalidations WHERE signal_id=%s', (sid,)).fetchone():
        return
    feed, side, at = event['instrument']['source'], event['direction'], event['occurred_at']
    parent = None
    if strategy in ('rsi', 'pin-bars') and policy.window_ms is not None:
        other = 'rsi' if strategy == 'pin-bars' else 'pin-bars'
        row = db.execute("""
            SELECT d.signal_id FROM brain_numeric.decisions d
            WHERE feed=%s AND direction=%s AND strategy=%s
              AND occurred_at >= %s AND occurred_at < %s
              AND NOT EXISTS (SELECT FROM brain_numeric.invalidations i WHERE i.signal_id=d.signal_id)
            ORDER BY occurred_at DESC,event_cursor DESC LIMIT 1
            """, (feed, side, other, at-policy.window_ms, at)).fetchone()
        parent = row[0] if row else None
    status, snapshot = frozen_stage(db, event)
    score, reason = rate(strategy, side, parent, snapshot and snapshot['stage'], policy)
    db.execute("""
        INSERT INTO brain_numeric.decisions
        (signal_id,event_cursor,feed,direction,strategy,timeframe,occurred_at,score,
         parent_id,stage_status,wyckoff,reason,policy)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
        ON CONFLICT (signal_id) DO NOTHING
        """, (sid, cursor, feed, side, strategy, event['timeframe'], at, score, parent,
              status, Jsonb(snapshot) if snapshot else None, reason, Jsonb(dict(asdict(policy),version=RULE_VERSION))))


def batch(db, policy=CANDIDATE_POLICY):
    with db.transaction():
        high, = db.execute('SELECT value FROM bot_runtime.signal_stream_clock WHERE id=1').fetchone()
        checkpoint = db.execute('SELECT last_cursor FROM brain_numeric.checkpoint').fetchone()
        if checkpoint is not None and checkpoint[0] == high:
            return 0
        if checkpoint is None:
            db.execute("""INSERT INTO brain_numeric.checkpoint VALUES(true,%s,%s)
                          ON CONFLICT DO NOTHING""", (high, high))
            return 0
        last, = db.execute('SELECT last_cursor FROM brain_numeric.checkpoint FOR UPDATE').fetchone()
        if last > high:
            raise ValueError('Source clock moved backwards or concurrent worker')
        if last == high:
            return 0
        rows = db.execute("""SELECT cursor,payload FROM bot_runtime.signal_events
                             WHERE cursor>%s AND cursor<=%s ORDER BY cursor LIMIT 500""",
                          (last, high)).fetchall()
        if len(rows) != min(500, high-last):
            raise ValueError('Gap in committed signal stream')
        for cursor, event in rows:
            if cursor != last+1:
                raise ValueError('Nonconsecutive cursor')
            apply(db, cursor, event, policy)
            last = cursor
        db.execute('UPDATE brain_numeric.checkpoint SET last_cursor=%s', (last,))
        return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('command', choices=['run', 'once', 'recent'])
    args = parser.parse_args()
    with psycopg.connect(os.environ['BRAIN_NUMERIC_DATABASE_URL'], autocommit=True) as db:
        restricted, = db.execute("""
            SELECT rolname='brain_numeric_worker' AND NOT (rolsuper OR rolbypassrls OR
                rolcreaterole OR rolcreatedb OR rolreplication) AND NOT EXISTS (
                SELECT FROM pg_catalog.pg_tables WHERE schemaname='bot_runtime'
                AND has_table_privilege(current_user,format('%I.%I',schemaname,tablename),
                                        'INSERT,UPDATE,DELETE,TRUNCATE,TRIGGER'))
            FROM pg_catalog.pg_roles WHERE rolname=current_user
            """).fetchone()
        if not restricted:
            raise PermissionError('A separate read-only source login brain_numeric_worker is required')
        if args.command == 'recent':
            for row in db.execute("""SELECT json_build_object('cursor',event_cursor,'id',signal_id,
                    'feed',feed,'timeframe',timeframe,'side',direction,'strategy',strategy,
                    'score',score,'reason',reason,'parent_id',parent_id,'policy',policy,
                    'stage_status',stage_status,'stage',wyckoff->>'stage',
                    'invalidated',EXISTS(SELECT FROM brain_numeric.invalidations i WHERE i.signal_id=d.signal_id))
                    FROM brain_numeric.decisions d ORDER BY event_cursor DESC LIMIT 25"""):
                print(json.dumps(row[0]))
            return
        while True:
            count = batch(db)
            if args.command == 'once':
                return
            if count < 500:
                time.sleep(5)


if __name__ == '__main__':
    main()
