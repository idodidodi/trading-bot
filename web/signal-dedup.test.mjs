import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {test} from 'node:test';
const source=fs.readFileSync(new URL('./app.js',import.meta.url),'utf8');
function setup(){const ctx=vm.createContext({Intl,page:0});vm.runInContext(source.slice(source.indexOf('const signalAssetFilter='),source.indexOf('function signalAssetControls(')),ctx);return ctx;}
const base={source:'kraken',market:'crypto',symbol:'kraken:Kraken:NEAR/USD',timeframe:'1h',direction:'bearish',candle_at:1000,pivot2:1000,confirmed_at:2000,signal_status:'confirmed'};
for(const strategy of ['rsi','pin-bars','bb-pin-bars','rsi-pb','ma-cross'])test(`${strategy}: duplicates spanning cursors appear once, with all comparisons and working next/previous`,async()=>{
 const ctx=setup(),key=strategy==='rsi'?'findings':'signals',wrap=(id,s)=>key==='findings'?{id,signal:s}:{id,...s};
 const duplicates=Array.from({length:6},(_,i)=>wrap('reference-'+i,{...base,pivot1:i,price1:3+i,rsi1:50+i}));
 const distinct=Array.from({length:51},(_,i)=>wrap('event-'+i,{...base,candle_at:3000+i,pivot2:3000+i}));
 let calls=0;
 ctx.request=async(path,body)=>{calls++;const n=body.cursor?.n??0;return n===0?{[key]:duplicates.slice(0,3),has_more:true,next_cursor:{n:1}}:n===1?{[key]:[...duplicates.slice(3),...distinct.slice(0,48)],has_more:true,next_cursor:{n:2}}:{[key]:[...distinct.slice(48),duplicates[0]],has_more:false,next_cursor:null};};
 ctx.path='/api/'+strategy+'?view=signals';ctx.key=key;
 const first=await vm.runInContext('filteredSignalPage(path,key)',ctx);
 assert.equal(calls,3);assert.equal(first[key].length,50);assert.equal(first.has_more,true);
 assert.deepEqual(Array.from(first[key][0].referenceFindings,r=>r.id),duplicates.map(r=>r.id));
 vm.runInContext('page=1',ctx);
 const second=await vm.runInContext('filteredSignalPage(path,key)',ctx);
 assert.deepEqual(Array.from(second[key],r=>r.id),['event-49','event-50']);assert.equal(second.has_more,false);
 vm.runInContext('page=0',ctx);const previous=await vm.runInContext('filteredSignalPage(path,key)',ctx);
 assert.equal(calls,3);assert.equal(previous[key][0].referenceFindings.length,6);assert.equal(duplicates[0].referenceFindings,undefined);
});
test('event identity preserves distinct providers, stages, timeframes, directions and RSI + PB setups',()=>{
 const ctx=setup();ctx.records=[{...base},...[{source:'other'},{market:'stock'},{symbol:'BTC/USD'},{timeframe:'4h'},{direction:'bullish'},{candle_at:1001},{pivot2:1001},{signal_status:'provisional'},{pinbar_direction:'bullish'},{archived:true}].map(p=>({...base,...p})),{symbol:'NEAR'},{symbol:'NEAR'}];
 assert.equal(vm.runInContext("groupSignalRecords(records,'signals','rsi-pb').length",ctx),ctx.records.length);
});
test('legacy momentum duplicates group without merging markets or dates',()=>{
 const ctx=setup();ctx.records=[{symbol:'BTC',market:'crypto',direction:'bullish',confirmed_at:1000},{symbol:'BTC',market:'crypto',direction:'bullish',confirmed_at:1000},{symbol:'BTC',market:'stock',direction:'bullish',confirmed_at:1000},{symbol:'BTC',market:'crypto',direction:'bullish',confirmed_at:2000}];
 assert.equal(vm.runInContext("groupSignalRecords(records,'signals','momentum').length",ctx),3);
});
test('duplicate-only tail has no empty Next page and malformed cursors fail safely',async()=>{
 const ctx=setup();ctx.request=async(path,body)=>({signals:[{...base}],has_more:!body.cursor,next_cursor:body.cursor?null:{n:1}});
 const result=await vm.runInContext("filteredSignalPage('/api/pin-bars','signals')",ctx);
 assert.equal(result.signals.length,1);assert.equal(result.has_more,false);
 vm.runInContext('signalHistoryCache.clear()',ctx);
 ctx.request=async()=>({signals:[{...base}],has_more:true,next_cursor:{n:1}});
 await assert.rejects(vm.runInContext("filteredSignalPage('/api/pin-bars','signals')",ctx),/Unable to advance/);
});
test('large distinct histories stop after one look-ahead page',async()=>{
 const ctx=setup();let calls=0;
 ctx.request=async(path,body)=>{calls++;const n=body.cursor?.n??0;return {signals:Array.from({length:50},(_,i)=>({...base,candle_at:1000+n*50+i})),has_more:true,next_cursor:{n:n+1}};};
 await vm.runInContext("filteredSignalPage('/api/pin-bars','signals')",ctx);
 assert.equal(calls,2);
});


test('reported NEAR 5m 11:55 event combines regular and hidden reference comparisons',async()=>{
 const ctx=setup();
 const signal={symbol:'kraken:Kraken:NEAR/USD',market:'crypto',timeframe:'5m',direction:'bearish',confirmed_at:1796032500000,pivot2:1796031900000,price2:2.9977,rsi2:57.14906167316935};
 const references=[
  [1796013900000,2.996,59.604519414507,null],
  [1796015100000,2.997,58.798839731292354,null],
  [1796017500000,2.993,56.61964932169026,null],
  [1796021700000,2.9995,57.560746970200185,'hidden'],
  [1796023500000,3.0041,57.53700636731658,'hidden'],
  [1796021100000,2.9989,57.3884464690036,'hidden']
 ];
 const rows=references.map(([pivot1,price1,rsi1,divergence_type],i)=>({id:'reference-'+i,signal:{...signal,pivot1,price1,rsi1,divergence_type}}));
 ctx.request=async(path,body)=>({findings:body.cursor?rows.slice(3):rows.slice(0,3),has_more:!body.cursor,next_cursor:body.cursor?null:{n:1}});
 const result=await vm.runInContext("filteredSignalPage('/api/findings?source=live','findings')",ctx);
 assert.equal(result.findings.length,1);assert.equal(result.has_more,false);
 assert.deepEqual(Array.from(result.findings[0].referenceFindings,r=>r.id),rows.map(r=>r.id));
 assert.equal(result.findings[0].referenceFindings.filter(r=>r.signal.divergence_type==='hidden').length,3);
});
