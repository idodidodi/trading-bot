from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import psycopg
from psycopg.types.json import Jsonb

from brain.reviewer import run, summarize


def check_feedback(test, db):
    installation, alice, bob = uuid4(), uuid4(), uuid4()
    db.execute("""CREATE SCHEMA auth;
        CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql AS
        $$ SELECT current_setting('request.jwt.claim.sub')::uuid $$;
        CREATE FUNCTION public.dashboard_can_view(uuid) RETURNS boolean LANGUAGE sql AS
        $$ SELECT current_setting('test.allowed')='true' $$;
        CREATE TABLE bot_runtime.runtime_control(id int,installation uuid,enabled boolean);
        CREATE FUNCTION public.dashboard_api(installation uuid,operation text,input jsonb DEFAULT '{}')
        RETURNS jsonb LANGUAGE sql AS $$ SELECT input $$;
        SET test.allowed='true'""")
    db.execute('INSERT INTO runtime_control VALUES(1,%s,true)', (installation,))
    for _ in range(2):
        db.execute(Path('brain/feedback.sql').read_text())
    db.execute("""INSERT INTO brain.signals VALUES
        ('test', 1, 'feed', 'bullish', 'pin-bars', '1h', 2000, true)""")

    def api(user, operation='/api/brain-feedback', **body):
        with db.transaction():
            db.execute('SET LOCAL ROLE authenticated')
            db.execute("SELECT set_config('request.jwt.claim.sub',%s,true)", (str(user),))
            return db.execute('SELECT public.dashboard_api(%s,%s,%s)',
                              (installation, operation, Jsonb(body))).fetchone()[0]

    test.assertEqual(api(alice, '/api/other', x=3), {'x': 3})
    db.execute("SET test.allowed='false'")
    with test.assertRaises(psycopg.errors.RaiseException):
        api(alice, action='list')
    db.execute("SET test.allowed='true'")
    db.execute('UPDATE runtime_control SET enabled=false')
    with test.assertRaises(psycopg.errors.RaiseException):
        api(alice, action='list')
    db.execute('UPDATE runtime_control SET enabled=true')
    card = api(alice, action='list')['cards'][0]
    vote = dict(action='vote', display=card['display'], choice='good', revision='0', note='private')
    with test.assertRaises(psycopg.errors.RaiseException):
        api(bob, **vote)
    result = api(alice, **vote)
    with test.assertRaises(psycopg.errors.RaiseException):
        api(alice, **vote)
    db.execute("""INSERT INTO brain.signals VALUES
        ('earlier', 2, 'feed', 'bullish', 'rsi', '1h', 1000, true)""")
    test.assertEqual(api(alice, action='list')['cards'][0]['rating']['stars'], 2)
    other = api(bob, action='list')['cards'][0]
    test.assertEqual(other['rating']['stars'], 4)
    test.assertEqual(other['note'], '')
    test.assertIsNone(other['choice'])
    vote.update(choice='clear', revision=result['revision'])
    cleared = api(alice, **vote)
    test.assertEqual(cleared['note'], '')
    vote.update(choice='bad', revision=cleared['revision'])
    api(alice, **vote)
    db.execute("UPDATE brain.signals SET active=false WHERE signal_id='earlier'")
    now = datetime.now(timezone.utc) + timedelta(days=7)
    db.execute('CREATE ROLE reviewer; GRANT USAGE ON SCHEMA brain TO reviewer; '
               'GRANT SELECT ON brain.review_input TO reviewer; GRANT INSERT ON brain.reviews TO reviewer')
    for forbidden in ['SELECT note FROM brain.votes', 'UPDATE brain.signals SET active=false']:
        with test.assertRaises(psycopg.errors.InsufficientPrivilege), db.transaction():
            db.execute('SET LOCAL ROLE reviewer')
            db.execute(forbidden)
    with db.transaction():
        db.execute('SET LOCAL ROLE reviewer')
        run(db, now)
        run(db, now)
    test.assertEqual(db.execute('SELECT count(*) FROM brain.reviews').fetchone()[0], 2)
    def week(user):
        return api(user, action='list')['review']['summary']['shadow-momentum-v1']['week']
    test.assertEqual(week(alice)['levels']['2'], dict(shown=1, good=0, bad=1))
    test.assertEqual(week(alice)['invalidated'], 1)
    test.assertEqual(week(bob)['rated'], 0)
    test.assertEqual(week(bob)['skipped'], 1)
    test.assertIsNone(week(alice)['rho'])
    test.assertEqual(db.execute("SELECT stars FROM brain.ratings WHERE signal_id='test'").fetchone(), (2,))
    db.execute("DELETE FROM brain.signals WHERE signal_id IN ('test','earlier')")


def check_summary(test):
    now = datetime.now(timezone.utc)
    rows = [dict(active=True, evidence=dict(stars=stars, strategy='rsi', timeframe='1h',
                direction='bullish', source='feed', occurred_at=i), choice=choice,
                voted_at=now, shown_at=now) for i in range(5)
            for stars, choice in [(2, 'good'), (4, 'bad')]]
    test.assertIsNone(summarize([])['rho'])
    test.assertEqual(summarize(rows)['rho'], -1)
    test.assertEqual([q['proposed_stars'] for q in summarize(rows)['questions']], [3, 3])
    test.assertIsNone(summarize(rows[:1])['questions'][0]['proposed_stars'])
