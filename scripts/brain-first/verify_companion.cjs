'use strict';
const assert=require('node:assert/strict');
const path=require('node:path');
const src=path.resolve(process.argv[2]);
const get=file=>require(path.join(src,file+'.cjs'));
const direct=get('main-demo-feed'),brain=get('brain-entry'),volume=get('strk-feed');
const t=36000000;
const p={kind:'rsi',direction:'bullish',payload:{frame:'1h',parent_at:t-3600000,reference:2}};
const row={source:'PF_ADAUSD',kind:'rsi',strategy:'rsi-follow-up',direction:'bullish',occurredAt:t,
 parents:[p],approval:{source:'brain-numeric-v1',id:'test'},since:2};
const s=direct.decode(row,1,t+600000,1,1);
assert.equal(s.approval.id,'test');
assert.equal(direct.decode(row,1,t+600001,1,1),null);
assert.equal(brain.request(s).feed,'kraken:Kraken:PF_ADAUSD');
const v={source:'PF_STRKUSD',side:'long',strategy:volume.STRATEGY,timeframe:'1h',hour_start:3600,
 hour_end:7200,checkpoint:4200,expires_at:4800,price:100,atr14:1,risk_fraction:.005,volume:10,
 rvol:6,acceleration:2,percentile_100:95};
const id=volume.STRATEGY+':3600',r={chat:'-5420465324',message:'5',id,event:id,payload:v};
assert.equal(volume.checkSignal(r,1,4700000),v);
assert.throws(()=>volume.checkSignal(r,1,4800000));
v.expires_at=4500;
assert.throws(()=>volume.checkSignal(r,1,4700000));
process.env.COMPANION_BRAIN_MIN_SCORE='5';
const feed=get('brain-feed');
for(const channel of ['group','volume','direct'])assert.match(feed.script(channel),/brain.companion_feed/);
assert.throws(()=>feed.script('scanner'));
delete process.env.COMPANION_BRAIN_MIN_SCORE;
assert.throws(()=>feed.script('direct'));
console.log('OK: actual decoder, preserved approval, ten-minute cutoff, STRK legacy expiry, channel and threshold guards');
const host=get('execution-host');
host.linux=true;
const subscriptions=get('signals');
assert.throws(()=>subscriptions.register({}, {}, {}, {}),/Brain/);
subscriptions.monitorSignals(null,null,null).then(()=>console.log('OK: legacy automatic subscription blocked on Linux'));
