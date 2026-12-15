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
