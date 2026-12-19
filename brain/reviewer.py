"""Weekly personal preference review. Its only write is a private report."""
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import groupby
import os
from statistics import correlation

import psycopg
from psycopg.types.json import Jsonb


def ranks(values):
    result = [0] * len(values)
    offset = 0
    for _, indices in groupby(sorted(range(len(values)), key=values.__getitem__),
                              key=values.__getitem__):
        positions = list(indices)
        # Compute tied ranks from the number of strictly lower observations.
        rank = offset + (len(positions) + 1) / 2
        offset += len(positions)
        for index in positions:
            result[index] = rank
    return result


def summarize(rows):
    levels = defaultdict(lambda: dict(shown=0, good=0, bad=0))
    scores, choices = [], []
    invalid = late = 0
    groups = defaultdict(list)
    for row in rows:
        if not row['active']:
            invalid += 1
            continue
        card = row['evidence']
        stars = card['stars']
        bucket = levels[stars]
        bucket['shown'] += 1
        choice = row['choice']
        if choice not in ('good', 'bad'):
            continue
        bucket[choice] += 1
        scores.append(stars)
        choices.append(int(choice == 'good'))
        late += row['voted_at'] - row['shown_at'] > timedelta(days=1)
        key = (card['strategy'], card['direction'], card['timeframe'],
               card.get('prior_momentum'), stars)
        groups[key].append((choice, card))

    rho = None
    if len(set(scores)) > 1 and len(set(choices)) > 1:
        rho = round(correlation(ranks(scores), ranks(choices)), 3)
    questions = []
    for (strategy, side, frame, trend, stars), votes in groups.items():
        expected = 'bad' if stars >= 3 else 'good'
        examples = [card for vote, card in votes if vote == expected]
        if not examples:
            continue
        repeated = len(votes) >= 5 and len(examples) / len(votes) >= .8
        questions.append(dict(strategy=strategy, side=side, frame=frame, trend=trend,
                              stars=stars, choice=expected, count=len(examples), total=len(votes),
                              examples=[dict(source=c['source'], at=c['occurred_at'])
                                        for c in examples[:3]],
                              proposed_stars=(stars + (1 if expected == 'good' else -1))
                              if repeated else None))
    warnings = []
    if len(scores) < 10:
        warnings.append('Small sample. Collect more votes before drawing conclusions.')
    if late:
        warnings.append(f'{late} votes came more than a day after first display.')
    coverage = [(b['good'] + b['bad']) / b['shown'] for b in levels.values()]
    if coverage and max(coverage) - min(coverage) >= .3:
        warnings.append('Voting coverage varies across star levels.')
    return dict(levels=levels, rated=len(scores), skipped=len(rows)-invalid-len(scores),
                invalidated=invalid, rho=rho, warnings=warnings, questions=questions)


def run(db, now):
    today = now.astimezone(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    end = today - timedelta(days=today.weekday())
    start = end - timedelta(weeks=1)
    prior = start - timedelta(weeks=4)
    users = defaultdict(lambda: defaultdict(lambda: {'week': [], 'previous': []}))
    # Include late votes in the week they arrive. Deduplicate edits as of cutoff.
    rows = db.execute("""
        SELECT DISTINCT ON (installation,viewer,signal_id)
               installation,viewer,version,shown_at,evidence,active,choice,voted_at
        FROM brain.review_input
        WHERE shown_at < %s AND (voted_at IS NULL OR voted_at < %s)
          AND (shown_at >= %s OR voted_at >= %s)
        ORDER BY installation,viewer,signal_id,id DESC
        """, (end, end, prior, prior))
    for installation, viewer, version, shown, evidence, active, choice, voted in rows:
        when = voted or shown
        if when >= prior:
            period = 'week' if when >= start else 'previous'
            users[installation, viewer][version][period].append(
                dict(shown_at=shown, evidence=evidence, active=active, choice=choice, voted_at=voted))
    for (installation, viewer), versions in users.items():
        report = {version: {period: summarize(items) for period, items in periods.items()}
                  for version, periods in versions.items()}
        db.execute("""INSERT INTO brain.reviews(installation,viewer,week_end,report)
                      VALUES (%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                   (installation, viewer, end.date(), Jsonb(report)))


if __name__ == '__main__':
    with psycopg.connect(os.environ['BRAIN_REVIEW_DATABASE_URL']) as connection:
        run(connection, datetime.now(timezone.utc))
