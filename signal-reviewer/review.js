// Evaluate ordered quotes. Assume exact fills at each threshold.
function review({ direction, entry, quotes }) {
  const valid = price => Number.isFinite(price) && price > 0;
  const side = direction === 'Long' ? 1 : -1;
  const available = valid(entry);
  const stop = available ? entry * (1000 - side * 5) / 1000 : null;
  const target = available ? entry * (100 + side) / 100 : null;
  let best = entry, worst = entry, trail = null, targetTime = null;

  function result(status, time, price, complete = false) {
    const change = value => valid(value) && available ? (side * (value - entry) / entry * 100 || 0) : null;
    const move = change(price);
    return {
      status, time, price, complete, stop, target, targetTime, trail,
      firstHit: trail !== null ? 'TP' : status === 'Stop loss' ? 'SL' : null,
      best: move === null ? null : change(best), worst: move === null ? null : change(worst),
      percent: move === null || trail === null ? move : (1 + move) / 2
    };
  }

  if (!available || !quotes?.length) return result('Awaiting data', null, null);
  for (const [time, price] of quotes) {
    if (!valid(price)) return result('Missing quote', time, null);
    if (trail === null && side * (price - stop) <= 0) {
      worst = stop;
      return result('Stop loss', time, stop, true);
    }
    if (trail !== null && side * (price - trail) <= 0) {
      return result('Trailing stop', time, trail, true);
    }
    if (side * (price - best) > 0) best = price;
    if (side * (price - worst) < 0) worst = price;
    if (side * (best - target) >= 0) {
      targetTime ??= time;
      trail = best * (1000 - side * 5) / 1000;
    }
  }
  return result(trail === null ? 'Tracking' : 'Trailing half', ...quotes.at(-1));
}

const resolutions = {'4h':240, '1h':60, '30m':30, '15m':15, '5m':5, '1m':1};

function validBar([start, end, open, high, low, close]) {
  return end > start && [open, high, low, close].every(p => Number.isFinite(p) && p > 0)
    && high >= Math.max(open, close) && low <= Math.min(open, close);
}

// A gap, overlapping bar, or different price range can change which stop fired.
function subdivision(parent, series, interval) {
  const [start, end, open, high, low, close] = parent;
  if (interval >= end - start || (end - start) % interval) return null;
  let left = 0, right = series.length;
  while (left < right) {
    const mid = Math.floor((left + right) / 2);
    if (series[mid][0] < start) left = mid + 1;
    else right = mid;
  }
  const count = (end - start) / interval;
  if (left + count > series.length) return null;
  const bars = series.slice(left, left + count);
  if (bars.some((bar, i) => !validBar(bar) || bar[0] !== start + i * interval ||
      bar[1] !== bar[0] + interval)) return null;
  if (bars[0][2] !== open || bars.at(-1)[5] !== close ||
      Math.max(...bars.map(b => b[3])) !== high || Math.min(...bars.map(b => b[4])) !== low) return null;
  return bars;
}

function replay(direction, entry, bars, highFirst) {
  const quotes = [];
  for (const [, end, open, high, low, close] of bars) {
    if (open == null) {
      quotes.push([end, null]);
      break;
    }
    quotes.push([end, open], [end, highFirst ? high : low], [end, highFirst ? low : high], [end, close]);
  }
  return review({direction, entry, quotes});
}

// Only replace the earliest disputed candle. Replaying the prefix preserves
// the original target, partial return and trailing high/low across refinements.
function reviewCandles(direction, at, candles, lower = {}) {
  const index = candles.findIndex(bar => bar[1] === at);
  const entry = index < 0 ? null : candles[index][5];
  const missing = status => ({entry, r: {...review({direction, entry, quotes: []}), status}});
  if (!Number.isFinite(entry) || entry <= 0) return missing('Missing signal price');
  const bars = [];
  let previous = at;
  for (const bar of candles.slice(index + 1)) {
    if (bar[0] < previous || !validBar(bar)) {
      bars.push([bar[0], bar[1], null]);
      break;
    }
    bars.push(bar);
    previous = bar[1];
  }
  const frames = new Set();
  while (true) {
    const first = replay(direction, entry, bars, true);
    const second = replay(direction, entry, bars, false);
    if (first.status === second.status && first.price === second.price && first.time === second.time) {
      for (const field of ['best', 'worst']) {
        if (first[field] !== second[field]) first[field] = null;
      }
      return {entry, r: {...first, frames: [...frames]}};
    }
    const time = Math.min(first.time, second.time);
    const i = bars.findIndex(bar => bar[1] === time);
    let children;
    for (const [frame, minutes] of Object.entries(resolutions)) {
      if (!lower[frame]) continue;
      children = subdivision(bars[i], lower[frame], minutes * 60000);
      if (children) {
        frames.add(frame);
        bars.splice(i, 1, ...children);
        break;
      }
    }
    if (!children) {
      const result = missing('Ambiguous candle');
      if (first.firstHit === 'TP' && second.firstHit === 'TP') {
        result.r.firstHit = 'TP';
        result.r.targetTime = first.targetTime;
      }
      result.r.frames = [...frames];
      result.r.disputedAt = time;
      result.r.minuteTie = bars[i][1] - bars[i][0] === 60000;
      return result;
    }
  }
}

if (typeof module !== 'undefined') module.exports = Object.assign(review, {reviewCandles});
