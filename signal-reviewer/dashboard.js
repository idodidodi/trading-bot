const samples = {
  'US Stocks': [
    ['NVDA', 'Long', '15:20', 140, [['15:25', 139.8], ['15:40', 142.1], ['15:55', 141.96]]],
    ['AMD', 'Short', '15:10', 120, [['15:15', 119.7], ['15:55', 120.36]]],
    ['MSFT', 'Long', '15:05', 420, []],
    ['AAPL', 'Long', '14:40', 240, [['14:55', 242.4], ['15:25', 246], ['15:45', 244.7]]],
    ['TSLA', 'Short', '14:35', 350, [['14:45', 349], ['15:00', 352]]]
  ],
  'Crypto': [
    ['BTC/USDT', 'Short', '15:30', 96000, [['15:40', 94600], ['15:55', 94700]]],
    ['ETH/USDT', 'Long', '15:05', 3200, [['15:35', 3210], ['15:55', 3224]]],
    ['SOL/USDT', 'Short', '14:50', 160, [['15:10', 156], ['15:20', 157]]],
    ['XRP/USDT', 'Long', '14:20', 2, [['14:35', 1.99]]]
  ]
};
let groups, group;
let historyView = false;
const views = document.querySelector('#views');
const tabs = document.querySelector('#groups');
const results = document.querySelector('#results');
const price = value => Number.isFinite(value)
  ? value.toLocaleString('en-US', {minimumFractionDigits: 2, maximumFractionDigits: 5})
  : 'Unavailable';

function percent(value) {
  if (!Number.isFinite(value)) return 'Unavailable';
  const tone = value > 0 ? 'gain' : value < 0 ? 'loss' : '';
  return `<span class="${tone}">${value > 0 ? '+' : ''}${value.toFixed(2)}%</span>`;
}

function stamp(value) {
  if (typeof value === 'string') return value;
  return value == null ? 'Unavailable' : new Date(value).toISOString().slice(0, 16).replace('T', ' ');
}

function escapeText(value) {
  const span = document.createElement('span');
  span.textContent = value;
  return span.innerHTML;
}

function card({ symbol, direction, start, entry, r, context }) {
  const fields = [
    ['Signal price', price(entry)], [r.complete ? 'Final price' : 'Latest price', price(r.price)],
    ['Initial stop', price(r.stop)], ['Half target', price(r.target)],
    ['Trailing stop', r.trail !== null ? price(r.trail) : r.price === null ? 'Unavailable' : 'Inactive']
  ];
  const key = encodeURIComponent(JSON.stringify([group, symbol, direction, start, context]));
  return `<article data-key="${key}">
    <div class="heading"><h2>${escapeText(symbol)}</h2><span class="pill">${direction.toUpperCase()} · ${r.firstHit ? r.firstHit + ' first · ' : ''}${r.status}</span>
      <small>${context ? escapeText(context) + ' · ' : ''}Signal at ${stamp(start)}</small></div>
    <div class="return">${r.complete ? 'Final' : 'Current'} signal return
      <strong>${percent(r.percent)}</strong>
      <small>${r.complete ? 'Completed' : 'As of'} ${stamp(r.time)}</small>
    </div>
    <div class="range">Best ${percent(r.best)} &nbsp; Worst ${percent(r.worst)} · Before weighting</div>
    <dl>${fields.map(([label, value]) => `<div><dt>${label}</dt><dd>${value}</dd></div>`).join('')}</dl>
    ${r.firstHit === 'TP' && r.status === 'Ambiguous candle' ? '<p class="range">Half reached +1%. The trailing exit is uncertain.</p>' : ''}
    ${r.frames?.length ? `<p class="range">Finer candles checked · ${r.frames.join(' → ')}</p>` : ''}
    <details><summary>Review details</summary>
      <p>${r.trail !== null
        ? `At ${stamp(r.targetTime)}, half reached +1% at ${price(r.target)}. The result combines that half with the remaining half at the ${r.complete ? 'trailing stop' : 'latest price'}.`
        : r.complete ? 'The initial stop was reached before the target. The full signal ended at −0.5%.'
        : r.status === 'Ambiguous candle' ? (r.minuteTie
          ? `The 1m candle ending ${stamp(r.disputedAt)} UTC still permits different exit sequences. The result is unavailable.`
          : `The candle ending ${stamp(r.disputedAt)} UTC has conflicting outcomes. Complete matching finer candles are unavailable.`)
        : r.price === null ? 'A signal price or follow-up candle is unavailable.' : 'The full signal is still being evaluated. The trailing stop starts at the half target.'}</p>
      <p>Simulations assume exact threshold fills and exclude fees and slippage.</p>
    </details>
  </article>`;
}

function render() {
  for (const button of tabs.children) button.setAttribute('aria-pressed', button.textContent === group);
  const rows = groups[group];
  for (const [index, button] of [...views.children].entries()) {
    const completed = index === 1;
    button.textContent = `${completed ? 'History' : 'Live signals'} (${rows.filter(row => row.r.complete === completed).length})`;
    button.setAttribute('aria-pressed', completed === historyView);
  }
  const expanded = new Set([...results.querySelectorAll('details[open]')].map(item => item.closest('article').dataset.key));
  results.innerHTML = rows.filter(row => row.r.complete === historyView)
    .sort((a, b) => historyView ? String(b.r.time).localeCompare(String(a.r.time)) : 0)
    .map(card).join('') || '<p>No signals in this view.</p>';
  for (const article of results.querySelectorAll('article')) {
    if (expanded.has(article.dataset.key)) article.querySelector('details').open = true;
  }
}

function addButton(parent, label, select) {
  const button = document.createElement('button');
  button.textContent = label;
  button.onclick = () => { select(); render(); };
  parent.append(button);
}
function display(data, asOf) {
  groups = data;
  if (!Object.hasOwn(groups, group)) {
    group = Object.keys(groups).find(name => groups[name].length) || Object.keys(groups)[0];
    historyView = false;
  }
  tabs.replaceChildren();
  for (const name of Object.keys(groups)) addButton(tabs, name, () => { group = name; });
  render();
  if (!document.querySelector('#samples')) return;
  document.querySelector('.badge').textContent = asOf ? 'Read-only · Snapshot' : 'Read-only · Sample data';
  document.querySelector('.notice').textContent = asOf
    ? `Simulated signals only · Snapshot at ${stamp(asOf)} UTC. Tracking starts at the confirmation close and uses matching finer candles down to 1m when needed. Times are candle closes in UTC. No trades were placed.`
    : 'Simulated signal results only. No trades were placed. All times are UTC on 15 Dec 2026.';
  document.querySelector('#samples').hidden = !asOf;
  document.querySelector('#error').textContent = '';
}

function showSamples() {
  const data = {};
  for (const [name, rows] of Object.entries(samples)) {
    data[name] = rows.map(([symbol, direction, start, entry, quotes]) =>
      ({symbol, direction, start, entry, r: review({direction, entry, quotes})}));
  }
  display(data);
}

function loadSnapshot({version, groups, candles, asOf, lower = {}}) {
  const validTime = t => Number.isSafeInteger(t) && t > 0 && t < 8640000000000000;
  if (version !== 1 || !validTime(asOf) || !Array.isArray(groups) || !groups.length) throw Error();
  const data = Object.create(null);
  const directions = new Map([['bullish', 'Long'], ['bearish', 'Short'], ['buy', 'Long'], ['sell', 'Short']]);
  for (const frames of Object.values(lower)) {
    for (const [name, series] of Object.entries(frames)) {
      if (!Object.hasOwn(resolutions, name) || !Array.isArray(series) ||
          series.some((bar, i) => !Array.isArray(bar) || bar.length !== 6 ||
            !validTime(bar[0]) || !validTime(bar[1]) || bar[1] > asOf ||
            (i && series[i - 1][1] > bar[0]))) throw Error();
    }
  }
  for (const series of Object.values(candles)) {
    if (!Array.isArray(series) || series.some(bar => !Array.isArray(bar) || bar.length !== 6 ||
        !validTime(bar[0]) || !validTime(bar[1]) || bar[1] > asOf)) throw Error();
  }
  for (const {name, signals} of groups) {
    if (typeof name !== 'string' || !name.trim() || name in data) throw Error();
    data[name] = signals.map(({symbol, strategy, timeframe, at, direction, series, feedKey}) => {
      direction = directions.get(direction);
      if (!direction || !validTime(at) || at > asOf ||
          ![symbol, strategy, timeframe, series].every(v => typeof v === 'string' && v)) throw Error();
      return {symbol, direction, start: at, context: `${strategy} · ${timeframe}`,
        ...reviewCandles(direction, at, Object.hasOwn(candles, series) ? candles[series] : [],
          Object.hasOwn(lower, feedKey) ? lower[feedKey] : {})};
    });
  }
  display(data, asOf);
}

const picker = document.querySelector('#snapshot');
if (picker) picker.onchange = async event => {
  const file = event.target.files[0];
  if (!file) return;
  event.target.value = '';
  try {
    loadSnapshot(JSON.parse(await file.text()));
  } catch {
    document.querySelector('#error').textContent = 'Unable to open this snapshot. The previous view is still displayed.';
  }
};
if (picker) document.querySelector('#samples').onclick = showSamples;
for (const completed of [false, true]) addButton(views, '', () => { historyView = completed; });
if (picker) showSamples();
