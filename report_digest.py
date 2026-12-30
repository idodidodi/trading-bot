"""One durable delivery batch per simultaneous set of completed stock scans."""
from collections import defaultdict
from datetime import datetime
from html import escape
import hashlib
import json
import os
import threading
import time

import report_channels as channels
from local_settings import delivery_dry_run
from postgres_store import assert_worker
from stock_report_pdf import LABELS


def active():
    return os.getenv('PERIODIC_DIGEST_ENABLED', '').lower() == 'true'


def expected(run, custom):
    from stock_reports import schedules
    names = [name + ':' + job['day'] for name, job in schedules(run['scheduled_at']).items()
             if job['scheduled_at'] == run['scheduled_at']]
    return names + (['custom-stocks:' + name for name in names] if custom else [])


def group_ready(store, now):
    # One production worker owns dispatch. Lock ready rows while freezing membership.
    with store.connect() as db:
        waiting = defaultdict(dict)
        for key, raw in db.execute("""SELECT id,payload FROM stock_report_runs
                WHERE state='digest-ready' ORDER BY id FOR UPDATE"""):
            run = json.loads(raw)
            waiting[run['scheduled_at']][key] = run
        for group in waiting.values():
            keys = sorted(group)
            wanted = set(group[keys[0]]['digest_expected'])
            prior = db.execute("""SELECT id FROM stock_report_runs WHERE id=ANY(%s)
                AND state IN ('digest-batched','sent','incomplete','missed')""", (sorted(wanted),)).fetchall()
            pending = sorted(wanted.difference(group, (row[0] for row in prior)))
            # Reserve one poll interval before the 30-minute limit.
            cutoff = min(min(r['digest_ready'] + 1795, r['expires_at']/1000 - 60)
                         for r in group.values())
            if pending and now < cutoff:
                continue
            from periodic_markets import freeze
            if not freeze(db, group, prior, now):
                continue
            batch = hashlib.sha256('\n'.join(keys).encode()).hexdigest()
            db.execute('INSERT INTO report_digests(id,runs,pending,created) VALUES(%s,%s,%s,%s)',
                       (batch, keys, pending, now))
            db.execute("UPDATE stock_report_runs SET state='digest-batched' WHERE id=ANY(%s)", (keys,))


def summary_row(strategy, counts, links, evaluated):
    total = sum(counts)
    bullish = round(100 * counts[0] / total, 1) if total else None
    shares = ('—', '—') if not total else (f'{bullish:g}%', f'{100-bullish:g}%')
    cells = [escape(LABELS[strategy])]
    for count, url in zip(counts, links):
        cells.append(f'<a href="{escape(url)}">{count}</a>' if count
                     else '0' if evaluated else 'N/A')
    cells.extend(shares)
    colors = ('#142943', '#142943', '#142943', '#087451', '#ad3645')
    return '<tr>' + ''.join(
        f'<td style="padding:8px 3px;border-bottom:1px solid #dee7ef;color:{color};'
        f'text-align:{"left" if i == 0 else "center"}">{value}</td>'
        for i, (value, color) in enumerate(zip(cells, colors))) + '</tr>'


def render(runs, urls, pending, has_txt):
    from stock_reports import ZONE, DIRECTIONS
    first = runs[0]
    date = datetime.fromtimestamp(first['scheduled_at']/1000, ZONE).strftime('%d %b %Y')
    frames = ' + '.join(dict.fromkeys(run['frame'].title() for run in runs))
    heading = f'{frames} stock reports | {date}'
    lines = [f'📊 <b>{heading}</b>']
    # Temporary onboarding lines. Comment these out on January 12, 2027.
    lines.append('💡 Tap a report to view it online or download the original PDF.')
    if has_txt: lines.append('📧 TradingView TXT files are sent by email.')
    plain = [heading]
    summaries = ['<div style="font:14px Arial,sans-serif;color:#142943;max-width:640px">',
                 f'<h2>TradingView Watchlists</h2><p>{escape(heading)}</p>']
    details = []
    if pending:
        lines.append('⏳ Partial batch. Outstanding reports will follow when ready.')
        plain.append('Partial batch. Additional scans are pending.')
        summaries.append(f'<p>{plain[-1]}</p>')
    for run in runs:
        group = run.get('report_group', {})
        title = group.get('label','S&P 500') + ' · ' + run['frame'].title()
        prefix = f'{group.get("id","sp500")}-{run["frame"]}-{run["day"]}'
        if run['mode'] == 'preclose':
            title += ' · Provisional'
            prefix += '-preclose'
        lines.append('\n<b>' + escape(title) + '</b>')
        plain.append('\n' + title)
        summaries.append(f'<h3>{escape(title)} · Summary</h3>')
        reports = []
        if any(c.get('reason') for c in run['coverage']):
            lines.append('⚠️ Incomplete coverage')
            plain.append('Incomplete coverage')
            summaries.append('<p>Incomplete coverage</p>')
        summaries.append('<table style="width:100%;border-collapse:collapse;font-size:13px">'
                         '<tr style="background:#eef3f8">' + ''.join(
                             f'<th scope="col" style="padding:8px 2px">{label}</th>'
                             for label in ('Strategy', 'Bullish', 'Bearish', 'Bullish %', 'Bearish %'))
                         + '</tr>')
        for strategy in run['strategies']:
            counts, links = [], []
            parts = []
            evaluated = any(c['strategy']==strategy and not c.get('reason') for c in run['coverage'])
            for direction, icon in zip(DIRECTIONS, ('🟢','🔴')):
                name = f'{prefix}-{strategy}-{direction}.pdf'
                count = len({r['ticker'] for r in run['rows']
                             if r['strategy']==strategy and r['direction']==direction})
                counts.append(count)
                links.append(urls[name] if count else None)
                label = direction.title() + (f' ({count})' if count or evaluated else ' unavailable')
                if count:
                    reports.append(f'<p><a href="{escape(urls[name])}">'
                                   f'{escape(LABELS[strategy])} {direction.title()}</a> ({count})</p>')
                    plain.append(f'{LABELS[strategy]} {label} — {urls[name]}')
                    label = f'<a href="{escape(urls[name])}">{label}</a>'
                parts.append(icon + ' ' + label)
            lines.append(escape(LABELS[strategy]) + '  ' + ' · '.join(parts))
            summaries.append(summary_row(strategy, counts, links, evaluated))
        summaries.append('</table>')
        coverage = prefix + '-coverage.pdf'
        if coverage in urls:
            lines.append(f'<a href="{escape(urls[coverage])}">Coverage notes</a>')
            plain.append('Coverage notes — ' + urls[coverage])
            reports.append(f'<p><a href="{escape(urls[coverage])}">Coverage notes</a></p>')
        if reports:
            details.append(f'<h3>{escape(title)} · Reports</h3>')
            details.extend(reports)
    for run in runs:
        section = run.get('periodic_markets')
        if section:
            heading, *items = section.splitlines()
            lines.extend(['\n<b>' + escape(heading) + '</b>', *map(escape, items)])
            plain.append('\n' + section)
            summaries.append('<h3>' + escape(heading) + '</h3>' + '<br>'.join(map(escape, items)))
    if not has_txt:
        lines.append('No matching watchlists to email.')
    if any('tradingview_symbols' in r and any(row['ticker'] not in r['tradingview_symbols']
           for row in r['rows']) for r in runs):
        plain.append('Verify unprefixed symbols before import. Exchange metadata was unavailable.')
        details.append(f'<p>{escape(plain[-1])}</p>')
    if has_txt:
        details.append('<p>TradingView TXT files are attached for import.</p>')
    html = ''.join(summaries + details) + '</div>'
    return '\n'.join(lines), 'TradingView Watchlists | ' + frames + ' | ' + date, '\n'.join(plain), html


def allowed(store):
    assert_worker(store)
    return not delivery_dry_run(store, os.getenv('DRY_RUN','false').lower() == 'true')


def dispatch(store, row, now):
    batch, keys, pending, created, published, sent, emailed = row
    with store.connect() as db:
        by_id = {key:json.loads(raw) for key,raw in db.execute(
            'SELECT id,payload FROM stock_report_runs WHERE id=ANY(%s) ORDER BY frame,id DESC', (keys,))}
        runs = list(by_id.values())
        docs = db.execute('SELECT filename,content,strategy FROM stock_report_documents WHERE run_id=ANY(%s) ORDER BY filename',
                          (keys,)).fetchall()
    if now >= min(r['expires_at'] for r in runs)/1000 and not sent:
        # Preserve the existing send window, especially for provisional signals.
        with store.connect() as db:
            db.execute("UPDATE stock_report_runs SET state='missed' WHERE id=ANY(%s)",(keys,))
            db.execute('UPDATE report_digests SET finished=true WHERE id=%s',(batch,))
        store.log('Periodic report window expired',batch[:12])
        return
    pdfs = {n:bytes(data) for n,data,_ in docs if n.endswith('.pdf') and not n.endswith('-no-matches.pdf')}
    txt = [(n,bytes(data)) for n,data,s in docs if s and n.endswith('.txt') and bytes(data).strip()]
    pdf_urls = {n:channels.link(n,data,created) for n,data in pdfs.items()}
    # Persist the exact page bytes before external effects so retries across a
    # software upgrade keep the same content-addressed URL and PDF expiry.
    pages = {n[:-5]+'.pdf':bytes(b) for n,b,_ in docs if n.endswith('.html')}
    if not published and not pages:
        from stock_report_html import pages as build_pages
        pages = build_pages(runs,pdf_urls,created)
        with store.connect() as db:
            for pdf_name,data in pages.items():
                filename = pdf_name[:-4]+'.html'
                db.execute("""INSERT INTO stock_report_documents(id,run_id,filename,strategy,caption,content)
                    SELECT run_id||':'||%s,run_id,%s,strategy,caption,%s FROM stock_report_documents
                    WHERE run_id=ANY(%s) AND filename=%s""",(filename,filename,data,keys,pdf_name))
    if pages and pages.keys()!=pdfs.keys():
        raise ValueError('Incomplete HTML batch')
    # Existing, already-published PDF-only batches keep their original links.
    urls = {n:channels.link(n[:-4]+'.html',data,created) for n,data in pages.items()} or pdf_urls
    if not published:
        for name,data in pdfs.items():
            if not allowed(store):
                return
            channels.publish(name,data,pdf_urls[name])
            if not allowed(store):
                return
            channels.publish(name[:-4]+'.html',pages[name],urls[name])
        with store.connect() as db:
            db.execute('UPDATE report_digests SET published=true WHERE id=%s',(batch,))
    body, subject, plain, html = render(runs,urls,pending,bool(txt))
    if not sent and allowed(store) and time.time() < min(r['expires_at'] for r in runs)/1000:
        try:
            channels.telegram(store,batch,body)
        except Exception:
            store.log('Periodic Telegram retry',batch[:12])
        else:
            with store.connect() as db:
                db.execute('UPDATE report_digests SET telegram=true WHERE id=%s',(batch,))
            sent = True
    remaining = [a for a in channels.RECIPIENTS if a not in emailed]
    if txt and remaining and allowed(store) and (sent or time.time() < min(r['expires_at'] for r in runs)/1000):
        accepted = channels.email(batch,subject,plain,txt,remaining,html=html)
        emailed.extend(accepted)
        with store.connect() as db:
            db.execute('UPDATE report_digests SET emailed=%s WHERE id=%s',(emailed,batch))
    if sent and (not txt or set(channels.RECIPIENTS).issubset(emailed)):
        with store.connect() as db:
            db.execute('UPDATE report_digests SET finished=true WHERE id=%s',(batch,))
            db.execute('UPDATE stock_report_documents SET delivered=true WHERE run_id=ANY(%s)',(keys,))
            for key,run in by_id.items():
                state = 'incomplete' if any(c.get('reason') for c in run['coverage']) else 'sent'
                db.execute('UPDATE stock_report_runs SET state=%s WHERE id=%s',(state,key))


def flush(store, now):
    with store.connect() as db:
        if not db.execute("""SELECT EXISTS(SELECT FROM stock_report_runs WHERE state='digest-ready')
                          OR EXISTS(SELECT FROM report_digests WHERE NOT finished AND retry<=%s)""",(now,)).fetchone()[0]:
            return
        policy = db.execute('SELECT payload FROM managed_config WHERE id=1').fetchone()
        if policy and not json.loads(policy[0]).get('stock_reports',{}).get('enabled'):
            return
    if not allowed(store):
        return
    group_ready(store,now)
    with store.connect() as db:
        rows = db.execute("""SELECT id,runs,pending,created,published,telegram,emailed
            FROM report_digests WHERE NOT finished AND retry<=%s ORDER BY created DESC""",(now,)).fetchall()
    for row in rows:
        with store.connect() as db:
            if not db.execute("""UPDATE report_digests SET retry=%s WHERE id=%s
                    AND NOT finished AND retry<=%s RETURNING id""",(now+300,row[0],now)).fetchone():
                continue
        try:
            dispatch(store,row,now)
        except Exception as exc:
            store.log('Periodic delivery retry',row[0][:12]+' '+type(exc).__name__)


def wake(store, stop):
    # Keep dispatch independent of the scan loop, including provider retries.
    if not hasattr(store,'report_event'):
        event = store.report_event = threading.Event()
        def loop():
            from daily_market_report import DailyReport
            daily = DailyReport()
            while stop is None or not stop.is_set():
                event.wait(5)
                event.clear()
                if stop is not None and stop.is_set():
                    return
                try:
                    daily.poll(store, time.time())
                except Exception as exc:
                    store.log('Daily market report unavailable', type(exc).__name__)
                try:
                    flush(store,time.time())
                except Exception as exc:
                    store.log('Periodic dispatch unavailable',type(exc).__name__)
        threading.Thread(target=loop,name='periodic-delivery',daemon=True).start()
    store.report_event.set()
