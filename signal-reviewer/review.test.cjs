const test = require('node:test');
const assert = require('node:assert/strict');
const review = require('./review.js');

for (const [direction, side] of [['Long', 1], ['Short', -1]]) {
  const run = (...prices) => review({direction, entry: 100, quotes: prices.map((price, i) => [i, price])});
  test(direction + ' initial stop ends tracking, even if later prices recover', () => {
    const r = run(100 - side * 0.5, 100 + side);
    assert.equal(r.complete, true);
    assert.equal(r.percent, -0.5);
    assert.equal(r.trail, null);
  });
  test(direction + ' exact target starts trailing and preserves half the gain', () => {
    const target = 100 + side;
    const r = run(target, 100 + side * 0.8);
    assert.equal(r.complete, false);
    assert.equal(r.targetTime, 0);
    assert.equal(r.trail, target * (1000 - side * 5) / 1000);
    assert.ok(Math.abs(r.percent - 0.9) < 1e-10);
  });
  test(direction + ' trail ratchets and ends at exact stop', () => {
    const best = 100 + side * 2;
    const stop = best * (1000 - side * 5) / 1000;
    const r = run(100 + side, best, best - side * 0.1, stop, 100);
    assert.equal(r.complete, true);
    assert.equal(r.time, 3);
    assert.equal(r.price, stop);
    assert.equal(r.percent, (1 + side * (stop - 100)) / 2);
  });
  test(direction + ' unavailable differs from flat', () => {
    assert.equal(run().percent, null);
    assert.equal(run().best, null);
    assert.equal(run(null, 101).percent, null);
    assert.equal(run(100).percent, 0);
  });
}

const {reviewCandles} = review;
const signal = [1, 2, 100, 110, 90, 100];
test('uses confirmation close and only subsequent bars', () => {
  const {r} = reviewCandles('Long', 2, [signal, [2, 3, 100, 100.1, 99.5, 100]]);
  assert.equal(r.percent, -0.5);
  assert.equal(r.time, 3);
});
test('ambiguous target and stop, missing entry, and ambiguous trail stay unavailable', () => {
  for (const bars of [[], [signal, [2, 3, 100, 101, 99.4, 100]], [signal, [2, 3, 100, 101, 100, 101]]]) {
    assert.equal(reviewCandles('Long', 2, bars).r.percent, null);
  }
});
test('a short trailing review ends at the threshold on the next bar', () => {
  const {r} = reviewCandles('Short', 2, [signal, [2, 3, 99, 99.1, 98.9, 99], [3, 4, 99, 100, 99, 100]]);
  assert.equal(r.status, 'Trailing stop');
  assert.equal(r.time, 4);
});
test('bad data after a stop cannot undo the result', () => {
  const {r} = reviewCandles('Long', 2, [signal, [2, 3, 99, 99, 99, 99], [3, 4, null, null, null, null]]);
  assert.equal(r.percent, -0.5);
});

const minute = 60000, at = minute;
const candle = (i, n, ...ohlc) => [at + i*minute, at + (i+n)*minute, ...ohlc];
const flat = i => candle(i, 1, 100, 100, 100, 100);
const coarse = [flat(-1), candle(0, 5, 100, 102, 99, 100)];
const stopped = [candle(0, 1, 100, 100, 99, 100), candle(1, 1, 100, 102, 100, 100), flat(2), flat(3), flat(4)];
const targetFirst = [candle(0, 1, 100, 100.9, 100, 100.9), candle(1, 1, 100.9, 101.2, 100.9, 101.2), candle(2,1,102,102,99,100), flat(3), flat(4)];

for (const direction of ['Long','Short']) {
  const mirror = bars => direction === 'Long' ? bars : bars.map(([s,e,o,h,l,c]) => [s,e,200-o,200-l,200-h,200-c]);
  test(direction + ' identical parent candles can produce opposite outcomes at 1m', () => {
    const bars = mirror(coarse);
    assert.equal(reviewCandles(direction, at, bars).r.status, 'Ambiguous candle');
    const loss = reviewCandles(direction, at, bars, {'1m': mirror(stopped)}).r;
    assert.equal(loss.status, 'Stop loss');
    assert.equal(loss.time, at+minute);
    const gain = reviewCandles(direction, at, bars, {'1m': mirror(targetFirst)}).r;
    assert.equal(gain.status, 'Trailing stop');
    assert.equal(gain.targetTime, at+2*minute);
    assert.equal(gain.time, at+3*minute);
    assert.ok(gain.percent > 1);
  });
}
test('drills from 15m to 5m to 1m, even if minute data covers only the disputed child', () => {
  const parent = [flat(-1), candle(0, 15, 100, 102, 99, 100)];
  const r = reviewCandles('Long', at, parent, {
    '5m': [coarse[1], candle(5,5,100,100,100,100), candle(10,5,100,100,100,100)],
    '1m': stopped
  }).r;
  assert.deepEqual(r.frames, ['5m','1m']);
  assert.equal(r.percent,-0.5);
});
test('no fabricated result from gaps, wrong extrema, malformed or overlapping bars', () => {
  for (const bars of [stopped.slice(1), stopped.slice(0,-1), [flat(0),...stopped.slice(1)],
      [stopped[0],stopped[1],flat(1),flat(3),flat(4)], [...stopped.slice(0,4), candle(4,1,100,100,100,99)]]) {
    assert.equal(reviewCandles('Long', at, coarse, {'1m':bars}).r.percent, null);
  }
});
test('same-minute collision still has no result', () => {
  const r = reviewCandles('Long', at, coarse, {'1m':[candle(0,1,100,102,99,100),flat(1),flat(2),flat(3),flat(4)]}).r;
  assert.equal(r.minuteTie,true);
  assert.equal(r.percent,null);
});
test('retains existing partial target and ratcheted stop across finer replay', () => {
  const bars = [flat(-1),candle(0,5,101,101,101,101),candle(5,5,101,102,100,100)];
  const lower = {'1m':[candle(5,1,101,101,100,100),candle(6,1,100,102,100,100),flat(7),flat(8),flat(9)]};
  const r = reviewCandles('Long',at,bars,lower).r;
  assert.equal(r.targetTime,at+5*minute);
  assert.equal(r.price,100.495);
});

test('target order can be certain when the trailing exit is not', () => {
  const bars = [flat(-1),candle(0,1,100,102,100,102)];
  const r = reviewCandles('Long', at, bars).r;
  assert.equal(r.firstHit, 'TP');
  assert.equal(r.percent, null);
  assert.equal(r.minuteTie, true);
});
