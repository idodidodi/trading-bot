"""Self-contained signed report pages. No browser requests for market data."""
from datetime import datetime
from html import escape
import json
import re
from zoneinfo import ZoneInfo

from stock_report_pdf import LABELS


def _time(ms, zone):
    return datetime.fromtimestamp(ms/1000, ZoneInfo(zone)).strftime('%d %b %H:%M')


def _page(run, pdf, title, tag, meta, stat, coverage, rows, foot, *, notes=False):
    provisional = run['mode'] == 'preclose'
    date = datetime.fromisoformat(run['day']).strftime('%d %b %Y')
    if provisional:
        tag = 'PROVISIONAL · ' + tag
        foot = 'The current candle is still forming. Signals may change before close. ' + foot
    fields = dict(TITLE=escape(title), TAG=escape(tag), META=escape(meta), PDF=escape(pdf),
                  DAY=date+' · '+run['frame'].title(), STAT=escape(stat), COVERAGE=coverage,
                  FOOT=escape(foot), MATCHES='Coverage notes' if notes else 'Matches',
                  CLASS='notes' if notes else 'signals', COLOR='#ffb4a7' if 'BEARISH' in tag else '#88e5c1',
                  QUERY='Find ticker or note' if notes else 'Find ticker or company',
                  SECTOR='All strategies' if notes else 'All sectors')
    headers = ['Ticker','Coverage note','Strategy'] if notes else [
        'Ticker','Company','Subsector' if run.get('report_group') else 'Sector',
        'Open','Snapshot' if provisional else 'Close','Market cap']
    fields['DATA'] = json.dumps([headers,rows],allow_nan=False,separators=(',',':')).replace('<',r'\u003c')
    return re.sub(r'__([A-Z]+)__',lambda m: fields[m[1]],TEMPLATE).encode('utf-8')


def pages(runs, pdf_urls, created):
    """Build coverage first so signal pages can point to the corresponding HTML."""
    from report_channels import link
    from stock_reports import coverage_issues, DIRECTIONS
    documents = {}
    for run in runs:
        group = run.get('report_group',{})
        label = group.get('label','S&P 500')
        prefix = f'{group.get("id","sp500")}-{run["frame"]}-{run["day"]}'
        if run['mode']=='preclose':
            prefix += '-preclose'
        total = len(run['membership']['members'])
        caps = run.get('market_caps',{})
        coverage = ''
        name = prefix+'-coverage.pdf'
        if name in pdf_urls:
            issues = coverage_issues(run)
            rows = [dict(t=x['ticker'],n=x['reason'],s=LABELS.get(x.get('strategy'),'All'))
                    for x in sorted(issues,key=lambda x:x['ticker'])]
            data = _page(run,pdf_urls[name],label+' · Coverage notes','DATA COVERAGE',
                         run['period']['label'],f'{len({x["t"] for x in rows})} securities with notes',
                         '',rows,'Limited history and missing company metadata do not by themselves exclude a signal.',notes=True)
            documents[name] = data
            url = link(name[:-4]+'.html',data,created)
            coverage = f'<a href="{escape(url)}">Coverage notes ↗</a>'
        for strategy in run['strategies']:
            checked = len({x['ticker'] for x in run['coverage'] if x.get('strategy')==strategy and not x.get('reason')})
            for direction in DIRECTIONS:
                name = f'{prefix}-{strategy}-{direction}.pdf'
                if name not in pdf_urls:
                    continue
                matches = sorted((r for r in run['rows'] if r['strategy']==strategy and r['direction']==direction),
                                 key=lambda r:(r['ticker'],r['start']))
                rows = []
                for r in matches:
                    cap = caps.get('values',{}).get(r['ticker'],{})
                    rows.append(dict(t=r['ticker'],n=r['name'],s=r['sector'],o=f'{r["open"]:,.2f}',
                                     c=f'{r["close"]:,.2f}',cap=cap.get('usd'),aum=cap.get('aum')))
                periods = {(r['start'],r['end']) for r in matches}
                if len(periods)==1:
                    start,end = next(iter(periods))
                    meta = ' · '.join(f'{_time(start,z)} – {_time(end,z)} {place}' for z,place in
                                      [('America/New_York','New York'),('Asia/Jerusalem','Israel')])
                else:
                    meta = run['period']['label']
                    for item,row in zip(rows,matches):
                        item['period'] = _time(row['start'],'America/New_York')+' – '+_time(row['end'],'America/New_York')+' NY'
                foot = 'USD · Split-adjusted candles from Alpaca. Latest available market values from '+caps.get('source','provider')+'.'
                if any(x['aum'] for x in rows):
                    foot += ' AUM means fund assets, shown separately when market cap is unavailable.'
                if strategy=='rsi':
                    foot += ' RSI signals use the pivot close.'
                documents[name] = _page(run,pdf_urls[name],label+' · '+LABELS[strategy],
                    direction.upper()+' SIGNALS',meta,f'{checked} of {total} securities evaluated for {LABELS[strategy]}',
                    coverage,rows,foot)
    if documents.keys()!=pdf_urls.keys():
        raise ValueError('Report page and PDF manifest mismatch')
    return documents


TEMPLATE = r'''<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex,nofollow,noarchive"><meta name="referrer" content="no-referrer">
<title>__TITLE__ · __DAY__</title>
<style>
*{box-sizing:border-box}body{margin:0;color:#142e39;background:#f4f6f7;font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
main,header>div{max-width:1130px;margin:auto;padding:0 26px}
header{background:#102f3c;color:white}
header>div{padding-block:24px 34px}.row,nav,.tools,.stats,.price{display:flex;align-items:center;gap:12px;flex-wrap:wrap}nav,.row{justify-content:space-between}.brand{font-size:12px;font-weight:700;letter-spacing:1.65px;display:flex;align-items:center;gap:10px}svg{vertical-align:middle}nav{color:#c2d4db;font-size:14px;border-bottom:1px solid #38525c;padding-bottom:21px}h1{font-size:clamp(29px,4vw,42px);letter-spacing:-1.3px;line-height:1.15;margin:10px 0 13px}h2{font-size:22px;margin:0;letter-spacing:-.5px}.tag{font-size:13px;color:__COLOR__;font-weight:650}.meta{color:#c2d4db;font-size:14px}.hero{margin-top:25px}a{color:#11645b;text-underline-offset:3px}a.pdf{display:inline-flex;align-items:center;gap:9px;text-decoration:none;color:white;border:1px solid #78939e;padding:10px 14px;border-radius:8px;font-weight:600;font-size:14px}.pdf:hover{background:#274753}.stats{padding:20px 0;color:#48606b;font-size:14px;justify-content:space-between}.stats b{color:#152f3a}.panel{background:white;border:1px solid #dbe2e5;border-radius:14px;overflow:hidden}.bar{padding:20px}.tools{gap:8px}input,select,button{font:inherit;color:inherit}input,select{background:#fff;border:1px solid #cfd9df;padding:10px 12px;border-radius:8px;font-size:14px;min-width:0}input{width:228px}select{max-width:200px}button{border:none;background:none;cursor:pointer;padding:0}button:hover{color:#087662}.count{font-size:14px;color:#576e78;font-weight:400;letter-spacing:0;margin-left:6px}
table{border-spacing:0;width:100%;font-size:14px;font-variant-numeric:tabular-nums}th,td{text-align:left;border-top:1px solid #e6ebee;padding:14px 15px}th{background:#eff4f6;color:#47606c;font-size:13px;font-weight:600;white-space:nowrap}th:first-child,td:first-child{padding-left:20px}
td:last-child,th:last-child{padding-right:20px}
td:first-child{font-weight:750;color:#10665d}
td:nth-child(3){color:#516874}
td:nth-child(n+4),th:nth-child(n+4){text-align:right;white-space:nowrap}tr:hover td{background:#f4faf8}footer{font-size:13px;color:#526975;padding:20px 0 32px}#empty{text-align:center;padding:25px}#mobileSort{display:none}
@media(max-width:760px){main,header>div{padding-inline:16px}
header>div{padding-block:18px 23px}nav{font-size:12px;padding-bottom:14px}.brand{font-size:10px;letter-spacing:1px}.hero{margin-top:18px;gap:16px}.meta{font-size:13px}.stats{gap:6px;padding-block:15px;font-size:13px}.bar{padding:15px}.tools{width:100%;display:grid;grid-template-columns:1fr 1fr}.tools>*{width:100%;max-width:none;font-size:16px}input{grid-column:1/-1}#mobileSort{display:block}thead{display:none}
table,tbody{display:block}tr{display:grid;grid-template-columns:1fr 1fr 1fr;border-top:1px solid #dce4e8;padding:15px;gap:3px 8px}
td,td:first-child,td:last-child{border:none;padding:0}
td:nth-child(-n+3){grid-column:1/-1}
td:first-child{font-size:17px}
td:nth-child(2){font-weight:550}
td:nth-child(3){font-size:13px}
td:nth-child(n+4){padding-top:8px;text-align:left;font-size:14px}
td:nth-child(n+4):before{display:block;content:attr(data-label);color:#617883;font-size:12px;margin-bottom:3px}}
.notes td:nth-child(2){text-align:left;white-space:normal}.notes td:nth-child(3){text-align:left}
td small{display:block;font-weight:400;color:#617883}
td{overflow-wrap:anywhere}
@media(max-width:900px){.meta{max-width:100%}.notes td:last-child{text-align:left}}
@media(max-width:760px){td:nth-child(n+4){white-space:normal}.notes td:nth-child(2){font-weight:400}.notes td:nth-child(3){font-weight:600}.tools{min-width:0}}
</style></head><body class="__CLASS__">
<header><div><nav><div class="brand"><svg width="26" height="21" viewBox="0 0 26 21" fill="none" stroke="#83e0bc" stroke-width="2"><path d="M3 9v12M12 3v15M21 0v13"/><path stroke-width="5" d="M3 12v6M12 6v8M21 3v7"/></svg>PERIODIC REPORTS</div><span>__DAY__</span></nav>
<div class="row hero"><div><div class="tag">__TAG__</div><h1>__TITLE__</h1><div class="meta">__META__</div></div>
<a class="pdf" id="pdf" href="__PDF__"><svg width="16" height="16" stroke="currentColor" stroke-width="1.6" fill="none"><path d="M8 1v10M4 7l4 4 4-4M1 11v4h14v-4"/></svg>Original PDF</a></div></div></header>
<main><div class="stats"><span>__STAT__</span>__COVERAGE__</div>
<section class="panel"><div class="row bar"><h2>__MATCHES__ <span class="count" aria-live="polite" id="count"></span></h2>
<div class="tools"><input id="q" type="search" placeholder="__QUERY__" aria-label="__QUERY__"><select id="sector" aria-label="Filter results"><option value="">__SECTOR__</option></select><select id="mobileSort" aria-label="Sort results"></select></div></div>
<table><thead><tr id="labels"></tr></thead><tbody id="rows"></tbody></table><div id="empty" hidden>No matches. Try a different ticker or sector.</div></section>
<footer>__FOOT__</footer></main>
<script>
const [titles,data]=__DATA__,keys=['t','n','s','o','c','cap'].slice(0,titles.length);
let key='t',dir=1;
const el=id=>document.getElementById(id);
for(const s of [...new Set(data.map(r=>r.s))].sort())el('sector').add(new Option(s,s))
for(const [i,k] of keys.entries()){
 const th=document.createElement('th'),btn=document.createElement('button');th.append(btn);el('labels').append(th);
 btn.onclick=()=>{dir=key===k?-dir:i<3?1:-1;key=k;draw()};
 for(const d of [1,-1])el('mobileSort').add(new Option(titles[i]+(d===1?' ↑':' ↓'),k+':'+d))
}
function value(r,k){return ['o','c'].includes(k)?Number(r[k].replaceAll(',','')):r[k]}
function cap(v){if(!v)return '—';for(const [n,s] of [[1e12,'T'],[1e9,'B'],[1e6,'M'],[1,'']])if(v>=n)return '$'+(v/n).toFixed(2)+s}
function draw(){
 const q=el('q').value.trim().toLowerCase(),s=el('sector').value;
 const matches=data.filter(r=>(!s||r.s===s)&&(r.t+' '+r.n).toLowerCase().includes(q));
 matches.sort((a,b)=>{let x=value(a,key),y=value(b,key);if(x==null||y==null)return (x==null)-(y==null);return dir*(typeof x==='string'?x.localeCompare(y):x-y)});
 el('count').textContent=matches.length+' of '+data.length;el('empty').hidden=!!matches.length;
 el('mobileSort').value=key+':'+dir;
 [...el('labels').children].forEach((th,i)=>{const active=keys[i]===key;th.setAttribute('aria-sort',active?(dir===1?'ascending':'descending'):'none');th.firstChild.textContent=titles[i]+(active?(dir===1?' ↑':' ↓'):' ↕')});
 el('rows').replaceChildren();
 for(const r of matches){const tr=el('rows').insertRow();keys.forEach((k,i)=>{const td=tr.insertCell();td.dataset.label=titles[i];td.textContent=k==='cap'?(r.aum?'AUM '+cap(r.aum):cap(r[k])):i>=3?'$'+r[k]:r[k];if(k==='n'&&r.period){const date=document.createElement('small');date.textContent=r.period;td.append(date)}})}
}
el('q').oninput=el('sector').onchange=draw;el('mobileSort').onchange=e=>{const parts=e.target.value.split(':');key=parts[0];dir=Number(parts[1]);draw()};draw()
</script></body></html>
'''
