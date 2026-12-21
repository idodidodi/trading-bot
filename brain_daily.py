"""Private review of subjective preferences. No trade returns or rule updates."""
from datetime import datetime, time, timedelta
import os
from zoneinfo import ZoneInfo

import psycopg
from psycopg.types.json import Jsonb

ZONE = ZoneInfo('Asia/Jerusalem')
LOW_MAX, HIGH_MIN = 4, 6


def summarize(changes):
    report = dict(good=0, bad=0, unscored=0, neutral=0, agreement=0, candidates=[],
                  low_max=LOW_MAX, high_min=HIGH_MIN, basis='Subjective feedback only')
    for sid, card, score, version, choice, clicked in changes:
        report['good' if choice == 1 else 'bad'] += 1
        if score is None:
            report['unscored'] += 1
        elif LOW_MAX < score < HIGH_MIN:
            report['neutral'] += 1
        elif (score <= LOW_MAX and choice == 1) or (score >= HIGH_MIN and choice == -1):
            report['candidates'].append(dict(signal_id=sid, card=card, shown=score,
                rule_version=version, at=clicked.isoformat(),
                vote='Good' if choice == 1 else 'Bad',
                review='consider promotion' if choice == 1 else 'consider demotion'))
        else:
            report['agreement'] += 1
    report['status'] = 'feedback' if report['good'] + report['bad'] else 'no votes'
    return report


def run(db, now):
    day = now.astimezone(ZONE).date() - timedelta(days=1)
    start = datetime.combine(day,time.min,ZONE)
    end = start + timedelta(days=1)
    with db.transaction():
        for bot, actor in db.execute('SELECT bot,actor FROM brain_cards.reviewers').fetchall():
            changes = db.execute("""SELECT DISTINCT ON(signal_id)
                signal_id,card,shown,rule_version,choice,clicked FROM brain_cards.vote_changes
                WHERE bot=%s AND actor=%s AND clicked >= %s AND clicked < %s
                ORDER BY signal_id,seq DESC""",(bot,actor,start,end))
            db.execute("""INSERT INTO brain_cards.daily(bot,actor,day,report)
                VALUES(%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                (bot,actor,day,Jsonb(summarize(changes))))


if __name__ == '__main__':
    with psycopg.connect(os.environ['BRAIN_DAILY_DATABASE_URL']) as conn:
        run(conn,datetime.now(ZONE))
