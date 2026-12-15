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



// Compare both high/low orders. A candle close timestamps the observation,
// not an inferred trade time within the candle.
function reviewCandles(direction, at, candles) {
  const index = candles.findIndex(bar => bar[1] === at);
  const entry = index < 0 ? null : candles[index][5];
  const quotes = [];
  let previous = at;
  const missing = status => ({entry, r: {...review({direction, entry, quotes: []}), status}});
  if (!Number.isFinite(entry) || entry <= 0) return missing('Missing signal price');
  for (let i = index + 1; i < candles.length; i++) {
    const [start, end, open, high, low, close] = candles[i];
    if (start < previous || end <= start || ![open, high, low, close].every(p => Number.isFinite(p) && p > 0)
        || high < Math.max(open, close) || low > Math.min(open, close)) {
      quotes.push([end, null]);
      break;
    }
    previous = end;
    quotes.push([end, open], [end, high], [end, low], [end, close]);
  }
  const first = review({direction, entry, quotes});
  for (let i = 1; i + 1 < quotes.length; i += 4) {
    [quotes[i], quotes[i + 1]] = [quotes[i + 1], quotes[i]];
  }
  const second = review({direction, entry, quotes});
  if (first.status !== second.status || first.price !== second.price || first.time !== second.time) {
    return missing('Ambiguous candle');
  }
  for (const field of ['best', 'worst']) {
    if (first[field] !== second[field]) first[field] = null;
  }
  return {entry, r: first};
}

if (typeof module !== 'undefined') module.exports = Object.assign(review, {reviewCandles});
