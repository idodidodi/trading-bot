const test = require('node:test');
const assert = require('node:assert/strict');
const {matchesFilters,filterValue} = require('./filters.js');

const row = {symbol:'XRP/USD', timeframe:'1h', start:Date.UTC(2026,11,15,12),
  fields:{rsi2:52}, r:{firstHit:'TP', frames:['15m','1m'], percent:1.2449, status:'Trailing stop'}};
const condition = (field, op, value='') => ({field,op,value});
const match = (frames,...conditions) => matchesFilters(row,{frames,conditions},
  {'meta.rsi2':'number',start:'date',percent:'number'});
test('TF selection plus all conditions are required',()=>{
  const all=[condition('firstHit','is','TP'),condition('symbol','contains','xrp'),condition('meta.rsi2','ge','50')];
  assert.ok(match(['4h','1h'],...all));
  assert.ok(!match(['4h'],...all));
  assert.ok(!match([], ...all,condition('meta.rsi2','lt','52')));
  assert.ok(match([],condition('percent','is','1.24')));
});
test('missing fields stay unavailable and UTC dates retain minute precision',()=>{
  assert.ok(!match([],condition('entry','ne','0')));
  assert.ok(match([],condition('entry','missing'),condition('start','is','2026-12-15T12:00')));
  assert.equal(filterValue(row,'frame'),'1m');
  assert.equal(filterValue(row,'checked'),'1h → 15m → 1m');
});
