// Report groups have independent conditions. Timeframes are a multi-selection,
// and every additional condition must match.
const filterFields = {
  symbol: 'Symbol', instrument: 'Provider symbol', strategy: 'Strategy', direction: 'Direction',
  provider: 'Provider', status: 'Review status', firstHit: 'First hit', outcome: 'Return sign',
  reason: 'Uncertainty', frame: 'Finest candle used', checked: 'Candle path',
  start: 'Signal time (UTC)', time: 'Review time (UTC)', targetTime: 'TP time (UTC)',
  disputedAt: 'Disputed candle (UTC)', duration: 'Duration (minutes)', percent: 'Return (%)',
  best: 'Best move (%)', worst: 'Worst move (%)', entry: 'Signal price',
  price: 'Latest / final price', stop: 'Initial stop', target: 'Half target', trail: 'Trailing stop'
};
const numericFields = new Set(['duration','percent','best','worst','entry','price','stop','target','trail']);
const dateFields = new Set(['start','time','targetTime','disputedAt']);
const comparisons = {
  is: 'is', ne: 'is not', contains: 'contains', gt: '>', ge: '≥', lt: '<', le: '≤',
  missing: 'is unavailable', present: 'is available'
};

function filterValue(row, field) {
  const r = row.r;
  if (field.startsWith('meta.')) return row.fields?.[field.slice(5)];
  switch (field) {
    case 'duration': return Number.isFinite(r.time) && Number.isFinite(row.start) ? (r.time-row.start)/60000 : null;
    case 'outcome': return r.percent == null ? null : r.percent > 0 ? 'Positive' : r.percent < 0 ? 'Negative' : 'Flat';
    case 'reason': return r.status === 'Ambiguous candle'
      ? (r.minuteTie ? 'Same minute' : 'Missing or inconsistent finer candles')
      : r.percent == null ? 'Missing price data' : null;
    case 'frame': return r.frames?.at(-1) || row.timeframe;
    case 'checked': return [row.timeframe, ...(r.frames || [])].filter(Boolean).join(' → ');
    default: return Object.hasOwn(row, field) ? row[field] : r[field];
  }
}

function matchesFilters(row, state, types) {
  if (state.frames.length && !state.frames.includes(row.timeframe)) return false;
  return state.conditions.every(({field, op, value}) => {
    const actual = filterValue(row, field);
    if (op === 'missing') return actual == null;
    if (op === 'present') return actual != null;
    if (value === '') return true;
    if (actual == null) return false;
    const kind = types[field];
    let a = actual, b = value;
    if (kind === 'date') {
      if (!Number.isFinite(a)) return false;
      a = Math.floor(a / 60000);
      b = Math.floor(Date.parse(value + 'Z') / 60000);
    } else if (kind === 'number') {
      b = Number(value);
      if (!Number.isFinite(a) || !Number.isFinite(b)) return false;
      if (['percent','best','worst'].includes(field)) a = Number(a.toFixed(2));
    } else {
      a = String(a).toLowerCase();
      b = value.toLowerCase();
    }
    switch (op) {
      case 'is': return a === b;
      case 'ne': return a !== b;
      case 'contains': return String(a).includes(b);
      case 'ge': return a >= b;
      case 'le': return a <= b;
      case 'gt': return a > b;
      case 'lt': return a < b;
      default: return false;
    }
  });
}

function createFilters(host, refresh) {
  const states = new Map();
  let current, signature;
  const optionList = (label, items, value, change) => {
    const select = document.createElement('select');
    select.setAttribute('aria-label', label);
    for (const [key, name] of items) select.add(new Option(name, key));
    select.value = value;
    select.onchange = () => change(select.value);
    return select;
  };
  function action(label, callback) {
    const button = document.createElement('button');
    button.type = 'button';
    button.textContent = label;
    button.onclick = callback;
    return button;
  }
  return function apply(name, rows, mode, showControls = true) {
    if (showControls) host.hidden = name === undefined;
    if (name === undefined) return [];
    const key = JSON.stringify([mode, name]);
    const storageKey = 'review-filters:' + (window.Clerk?.session?.id || 'offline') + ':' + key;
    if (!states.has(key)) {
      let saved;
      try { saved = JSON.parse(sessionStorage.getItem(storageKey)); } catch { /* optional */ }
      const valid = Array.isArray(saved?.frames) && saved.frames.every(f => typeof f === 'string') &&
        Array.isArray(saved?.conditions) && saved.conditions.every(c => typeof c?.field === 'string' &&
          Object.hasOwn(comparisons, c.op) && typeof c.value === 'string');
      states.set(key, valid ? saved : {frames: [], conditions: []});
    }
    const state = states.get(key);
    if (!showControls && !state.frames.length && !state.conditions.length) return rows;
    const fields = {...filterFields}, types = {};
    for (const field in fields) types[field] = numericFields.has(field) ? 'number' : dateFields.has(field) ? 'date' : 'text';
    for (const row of rows) {
      for (const [field, value] of Object.entries(row.fields || {})) {
        const id = 'meta.' + field;
        fields[id] = field.replaceAll('_', ' ').replace(/^./, ch => ch.toUpperCase())
          .replace(/^(Rsi|Atr|Roc)/, part => part.toUpperCase());
        types[id] = /_at$|^pivot[12]$/.test(field) ? 'date' : typeof value === 'number' ? 'number' : 'text';
      }
    }
    if (state.conditions.length) {
      // Preserve the type of a selected field if its last signal ages out.
      for (const c of state.conditions) {
        if (types[c.field]) c.type = types[c.field];
        else types[c.field] = c.type || 'text';
      }
    }
    for (const {field} of state.conditions) fields[field] ??= field.slice(5) + ' (unavailable)';
    const filtered = rows.filter(row => matchesFilters(row,state,types));
    if (!showControls) return filtered;
    try { sessionStorage.setItem(storageKey, JSON.stringify(state)); } catch { /* in-memory only */ }
    const frames = [...new Set([...rows.map(row => row.timeframe).filter(Boolean), ...state.frames])];
    const order = ['1m','5m','15m','30m','1h','4h','daily','weekly','monthly'];
    frames.sort((a,b) => order.indexOf(a)-order.indexOf(b));
    const next = JSON.stringify([key,frames,fields,!!state.frames.length,state.conditions.map(c=>[c.field,c.op])]);
    if (current !== rows || next !== signature) {
      current = rows;
      signature = next;
      const active = host.contains(document.activeElement) ? [...host.querySelectorAll('input,select')].indexOf(document.activeElement) : -1;
      host.replaceChildren();
      const bar = document.createElement('div');
      bar.className = 'filter-bar';
      bar.append('TF');
      const all = action('All', () => { state.frames = []; refresh(); });
      all.dataset.frame = '';
      bar.append(all);
      for (const frame of frames) {
        const button = action(frame, () => {
          state.frames = state.frames.includes(frame) ? state.frames.filter(f => f !== frame) : [...state.frames,frame];
          refresh();
        });
        button.dataset.frame = frame;
        bar.append(button);
      }
      const count = document.createElement('span');
      count.className = 'filter-count';
      bar.append(count, action('+ Filter', () => {
        state.conditions.push({field:'symbol',op:'is',value:''});
        refresh();
      }), action('Clear', () => {
        state.conditions = [];
        state.frames = [];
        refresh();
      }));
      host.append(bar);
      state.conditions.forEach((condition, i) => {
        const line = document.createElement('div');
        line.className = 'filter-line';
        const {field, op, value} = condition;
        const kind = types[field] || 'text';
        const ops = ['is','ne', ...(kind === 'text' ? ['contains'] : ['gt','ge','lt','le']), 'missing','present'];
        line.append(i || state.frames.length ? 'AND' : 'Where',
          optionList('Field', Object.entries(fields), field, v => {
            Object.assign(condition, {field:v, op:'is', value:''});
            refresh();
          }),
          optionList('Operator', ops.map(id=>[id, comparisons[id]]), op, v => {
            condition.op = v;
            condition.value = '';
            refresh();
          }));
        if (op === 'missing' || op === 'present') line.append(document.createElement('span'));
        else if (kind === 'text' && op !== 'contains') {
          const choices = new Set(rows.map(row => filterValue(row, field)).filter(v=>v!=null).map(String));
          if (value) choices.add(value);
          line.append(optionList('Value', [['','Select…'], ...[...choices].sort().map(v=>[v,v])],
            value, v => { condition.value = v; refresh(); }));
        } else {
          const input = document.createElement('input');
          input.type = kind === 'date' ? 'datetime-local' : kind;
          if (kind === 'number') input.step = 'any';
          input.setAttribute('aria-label','Value');
          input.value = value;
          input.oninput = () => { condition.value = input.value; refresh(); };
          line.append(input);
        }
        const remove = action('×', () => {state.conditions.splice(i,1); refresh();});
        remove.setAttribute('aria-label','Remove condition');
        line.append(remove);
        host.append(line);
      });
      if (active >= 0) host.querySelectorAll('input,select')[active]?.focus({preventScroll:true});
    }
    host.querySelector('.filter-count').textContent = filtered.length + ' of ' + rows.length;
    host.querySelectorAll('[data-frame]').forEach(button => {
      const frame = button.dataset.frame;
      button.setAttribute('aria-pressed', frame ? state.frames.includes(frame) : !state.frames.length);
    });
    return filtered;
  };
}

function winRateLabel(rows) {
  let wins = 0, total = 0;
  for (const {r} of rows) {
    if (!r.complete || !Number.isFinite(r.percent)) continue;
    total++;
    if (r.percent > 0) wins++;
  }
  return total ? `Win rate ${(100 * wins / total).toFixed(1)}% · ${wins}/${total}` : 'Win rate unavailable';
}

if (typeof module !== 'undefined') module.exports = {matchesFilters,filterValue,winRateLabel};
