"""Additive user-supplied stock universe; reuse existing report schedules/rules."""
import csv
import hashlib
import io
import re
from platform_app import ROOT


def membership(path=None):
    path = path or ROOT / 'custom-report-stocks.txt'
    raw = path.read_bytes()
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8-sig')))
    if reader.fieldnames != ['Ticker', 'Company_Name', 'Subsector']:
        raise ValueError('Custom report list must contain Ticker, Company_Name, Subsector')
    members = {}
    for row in reader:
        ticker = (row.get('Ticker') or '').strip()
        if (None in row or not re.fullmatch(r'[A-Z][A-Z0-9.\-]{0,14}', ticker)
                or ticker in members or any(value is None for value in row.values())):
            raise ValueError('Invalid or duplicate custom report stock')
        members[ticker] = dict(name=row['Company_Name'].strip() or 'Unavailable',
                               sector=row['Subsector'].strip() or 'Unavailable')
    if not members:
        raise ValueError('Custom report list is empty')
    return dict(members=members, source='User merged stock list',
                revision=hashlib.sha256(raw).hexdigest(), fallback=False)


def jobs(now):
    from stock_reports import schedules
    snapshot = membership()
    for name, job in schedules(now).items():
        strategies = [s for s in job['strategies'] if s in ('rsi', 'pin-bars')]
        if name == 'monthly':
            strategies.append('pin-bars')
        if strategies:
            yield 'custom-stocks:' + name, dict(job, strategies=strategies,
                report_group=dict(id='custom-stocks', label='Custom Stocks'),
                membership=snapshot)


def run_due(store, rules, now, stop=None):
    from stock_reports import process
    for key, job in jobs(now):
        if stop is not None and stop.is_set():
            return
        process(store, key, rules, now, stop, job=job)
