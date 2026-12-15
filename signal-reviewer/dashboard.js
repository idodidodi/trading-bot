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
const filterRows = createFilters(document.querySelector('#filters'), render);
let sourceMode;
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

const reviewDate = new Intl.DateTimeFormat('en-US', {
  timeZone: 'UTC', weekday: 'long', month: 'short', day: 'numeric', year: 'numeric'
});

function detailStamp(value) {
  if (typeof value !== 'number') return stamp(value);
  const day = new Date(value).getUTCDate();
  const suffix = day >= 11 && day <= 13 ? 'th' : (['th', 'st', 'nd', 'rd'][day % 10] || 'th');
  const date = reviewDate.formatToParts(value)
    .map(part => part.type === 'day' ? part.value + suffix : part.value).join('');
  return date + ' ' + stamp(value).slice(-5);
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
        ? `At ${detailStamp(r.targetTime)}, half reached +1% at ${price(r.target)}. The result combines that half with the remaining half at the ${r.complete ? 'trailing stop' : 'latest price'}.`
        : r.complete ? 'The initial stop was reached before the target. The full signal ended at −0.5%.'
        : r.status === 'Ambiguous candle' ? (r.minuteTie
          ? `The 1m candle ending ${detailStamp(r.disputedAt)} UTC still permits different exit sequences. The result is unavailable.`
          : `The candle ending ${detailStamp(r.disputedAt)} UTC has conflicting outcomes. Complete matching finer candles are unavailable.`)
        : r.price === null ? 'A signal price or follow-up candle is unavailable.' : 'The full signal is still being evaluated. The trailing stop starts at the half target.'}</p>
      <p>Simulations assume exact threshold fills and exclude fees and slippage.</p>
    </details>
  </article>`;
}

// Browser-local layout only. Store explicit overrides so new non-crypto
// groups stay hidden and newly added crypto groups appear automatically.
const menu = document.createElement('details');
menu.className = 'group-menu';
menu.innerHTML = '<summary aria-label="Show or hide report groups" title="Show or hide report groups">•••</summary><div><strong>Visible tabs</strong></div>';
const options = menu.querySelector('div');
const context = document.createElement('div');
context.className = 'group-context';
context.popover = 'auto';
context.innerHTML = '<button type="button">Hide tab</button>';
document.body.append(context);
const hide = context.querySelector('button');
const preferenceKey = name => 'signal-reviewer:visible:' + name;
const overrides = new Map();

function visibleGroup(name) {
  if (overrides.has(name)) return overrides.get(name);
  try {
    const value = localStorage.getItem(preferenceKey(name));
    if (value !== null) return value === 'true';
  } catch { /* Storage may be disabled. */ }
  return /(^|\s\/\s)crypto(?:\s|$)/i.test(name);
}

function selectVisibleGroup() {
  const visible = Object.keys(groups).filter(visibleGroup);
  if (!visible.includes(group)) group = visible.find(name => groups[name].length) || visible[0];
}

function setVisible(name, visible) {
  overrides.set(name, visible);
  try { localStorage.setItem(preferenceKey(name), String(visible)); } catch { /* In-memory only. */ }
  selectVisibleGroup();
  render();
}

function openHideMenu(event, button, name) {
  event.preventDefault();
  menu.open = false;
  const rect = button.getBoundingClientRect();
  context.showPopover();
  context.style.left = Math.max(4, Math.min(event.clientX || rect.left, innerWidth - context.offsetWidth - 4)) + 'px';
  context.style.top = Math.max(4, Math.min(event.clientY || rect.bottom, innerHeight - context.offsetHeight - 4)) + 'px';
  hide.onclick = () => {
    context.hidePopover();
    setVisible(name, false);
    (tabs.querySelector('[aria-pressed=true]') || menu.querySelector('summary')).focus();
  };
  hide.focus();
}

function buildGroupTabs() {
  const names = Object.keys(groups);
  const current = [...tabs.querySelectorAll('.report-group')];
  if (current.length === names.length && names.every((name, i) => current[i].dataset.group === name)) return;
  context.hidePopover();
  tabs.replaceChildren();
  options.replaceChildren(options.querySelector('strong'));
  for (const name of names) {
    const button = addButton(tabs, name, () => { group = name; });
    button.className = 'report-group';
    button.dataset.group = name;
    const rate = document.createElement('span');
    rate.className = 'win-rate';
    rate.title = 'Profitable signals / completed signals with a known return, after filters';
    button.append(rate);
    button.oncontextmenu = event => openHideMenu(event, button, name);
    const label = document.createElement('label');
    const box = document.createElement('input');
    box.type = 'checkbox';
    box.onchange = () => setVisible(name, box.checked);
    label.append(box, name);
    options.append(label);
  }
  tabs.append(menu);
}

document.addEventListener('click', event => {
  if (!menu.contains(event.target)) menu.open = false;
});
document.addEventListener('keydown', event => {
  if (event.key === 'Escape' && menu.open) {
    menu.open = false;
    menu.querySelector('summary').focus();
  }
});
window.addEventListener('blur', () => context.hidePopover());

function render() {
  const rows = filterRows(group, groups[group], sourceMode);
  const boxes = options.querySelectorAll('input');
  tabs.querySelectorAll('.report-group').forEach((button, i) => {
    const name = button.dataset.group;
    button.hidden = !visibleGroup(name);
    boxes[i].checked = !button.hidden;
    button.setAttribute('aria-pressed', name === group);
    if (button.hidden) return;
    const filtered = name === group ? rows : filterRows(name, groups[name], sourceMode, false);
    button.querySelector('.win-rate').textContent = winRateLabel(filtered);
  });
  views.hidden = group === undefined;
  if (group === undefined) {
    results.textContent = 'All groups are hidden. Choose ••• to show a tab.';
    return;
  }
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
  return button;
}
function display(data, asOf) {
  sourceMode = asOf ? 'snapshot' : 'samples';
  groups = data;
  selectVisibleGroup();
  buildGroupTabs();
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
    data[name] = rows.map(([symbol, direction, start, entry, quotes], index) =>
      ({symbol, direction, start, entry, timeframe: index % 2 ? '1h' : '4h', strategy: index % 2 ? 'pin-bars' : 'rsi',
        context: index % 2 ? 'pin-bars · 1h' : 'rsi · 4h', r: review({direction, entry, quotes})}));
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
    data[name] = signals.map(({symbol, strategy, timeframe, at, direction, series, feedKey, fields, provider, instrument}) => {
      direction = directions.get(direction);
      if (!direction || !validTime(at) || at > asOf ||
          ![symbol, strategy, timeframe, series].every(v => typeof v === 'string' && v)) throw Error();
      return {symbol, direction, start: at, timeframe, strategy, provider, instrument, fields, context: `${strategy} · ${timeframe}`,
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
