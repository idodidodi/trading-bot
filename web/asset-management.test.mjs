import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {test} from 'node:test';

class Element {
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attrs={};this.textContent='';this.listeners={};this.classList={add(){},toggle(){}};}
 append(...children){this.children.push(...children);for(const child of children)if(child instanceof Element)child.parentNode=this;if(this.tag==='select'&&this.value===undefined)this.value=children[0]?.value||'';}
 prepend(...children){this.children.unshift(...children);for(const child of children)if(child instanceof Element)child.parentNode=this;}
 replaceChildren(...children){this.children=children;for(const child of children)if(child instanceof Element)child.parentNode=this;}
 remove(){if(this.parentNode)this.parentNode.children=this.parentNode.children.filter(c=>c!==this);}
 setAttribute(k,v){this.attrs[k]=v;}
 addEventListener(k,fn){this.listeners[k]=fn;}
 showModal(){this.open=true;}
 close(){this.open=false;this.listeners.close?.();}
 querySelectorAll(tag){return descendants(this).slice(1).filter(e=>e.tag===tag);}
}
const descendants=e=>[e,...e.children.filter(c=>c instanceof Element).flatMap(descendants)];
const text=e=>[e.textContent,...e.children.map(c=>c instanceof Element?text(c):String(c))].join(' ');
function setup(settings,saveError=null,hosted=false){
 const elements=new Map(),get=id=>{if(!elements.has(id))elements.set(id,new Element('div'));return elements.get(id);};
 const requests=[];
 const context=vm.createContext({window:hosted==='clerk'?{DASHBOARD_CONFIG:{authProvider:'clerk'},createClerkDashboard:async()=>{}}:hosted?{DASHBOARD_CONFIG:{supabaseUrl:'https://test.invalid'}}:{},document:{createTextNode:text=>String(text),getElementById:get,createElement:tag=>new Element(tag),createElementNS:(_,tag)=>new Element(tag)},sessionStorage:{getItem:()=>null,removeItem(){}},location:{pathname:'/logs'},fetch:async(url,options)=>{
  const body=options.body?JSON.parse(options.body):null;requests.push({url,body});
  if(url==='/api/assets'){
   if(body?.action==='bulk'){settings={...settings,revision:settings.revision+1,config:{...settings.config,assets:[...settings.config.assets,{id:body.tickers,provider:'csv',enabled:false,timeframes:['daily']}]}};}
   if(body?.action==='save'&&saveError)return {ok:false,json:async()=>({error:saveError})};
   return {ok:true,json:async()=>structuredClone(settings)};
  }
  return {ok:true,json:async()=>({rows:[]})};
 },URLSearchParams,AbortController,setTimeout,clearTimeout,Intl,Node:Element});
 vm.runInContext(fs.readFileSync(new URL('./app.js',import.meta.url),'utf8'),context);
 return {context,get,requests};
}
const asset={id:'BTCUSD',provider:'twelvedata',symbol:'BTC/USD',exchange:'Binance',market:'crypto',feed_confirmed:true,enabled:true,timeframes:['monthly','4h'],timeframe_providers:{'4h':'kraken'},scan_strategies:['rsi','bb-pin-bars'],tradingview_symbol:'BINANCE:BTCUSDT',path:'keep.csv'};
const settings={revision:17,config:{assets:[asset],timeframes:['weekly']},coverage:[]};
const formFor=get=>descendants(get('asset-content')).find(e=>e.tag==='form');
const submit=form=>form.onsubmit({preventDefault(){}});

test('provider identities and overrides map to exact managed assets; ambiguous symbols stay ambiguous',()=>{
 const {context}=setup(settings);
 assert.equal(vm.runInContext("assetMatches({symbol:'kraken:Kraken:BTC/USD'},"+JSON.stringify([asset])+")[0].id",context),'BTCUSD');
 const stock={id:'STOCK-AAPL',provider:'alpaca',symbol:'AAPL',exchange:'NASDAQ',market:'stock'};
 assert.equal(vm.runInContext("assetMatches({symbol:'alpaca:Alpaca-sip-split:AAPL'},"+JSON.stringify([stock])+")[0].id",context),'STOCK-AAPL');
 const fx={id:'EURUSD',provider:'oanda',symbol:'EUR/USD',exchange:'OANDA'};
 assert.equal(vm.runInContext("assetMatches({symbol:'oanda:OANDA-practice:EUR/USD'},"+JSON.stringify([fx])+")[0].id",context),'EURUSD');
 const dax={id:'DAX',provider:'yahoo',symbol:'^GDAXI',exchange:'XETRA',market:'index'};
 assert.equal(vm.runInContext("assetMatches({symbol:'yahoo:XETRA:^GDAXI'},"+JSON.stringify([dax])+")[0].id",context),'DAX');
 assert.equal(vm.runInContext("assetMatches({symbol:'BTC/USD'},"+JSON.stringify([asset,{...asset,id:'OTHER'}])+").length",context),2);
});

test('modal replaces/adds/removes timeframes, disables asset and preserves feed settings without navigating',async()=>{
 const {context,get,requests}=setup(settings);
 await vm.runInContext("openAssetManager({symbol:'BTCUSD',timeframe:'4h'})",context);
 assert.equal(get('asset-dialog').open,true);
 const form=formFor(get),inputs=descendants(form).filter(e=>e.tag==='input');
 inputs[0].checked=false;
 for(const input of inputs.filter(i=>['monthly','weekly','daily','4h','1h'].includes(i.value)))input.checked=['daily','1h'].includes(input.value);
 await submit(form);
 const saved=requests.find(r=>r.body?.action==='save').body;
 assert.equal(saved.revision,17);assert.equal(saved.asset.enabled,false);
 assert.deepEqual(saved.asset.timeframes,['daily','1h']);
 assert.deepEqual(saved.asset.timeframe_providers,asset.timeframe_providers);
 assert.deepEqual(saved.asset.scan_strategies,asset.scan_strategies);
 assert.equal(saved.asset.tradingview_symbol,asset.tradingview_symbol);
 assert.equal(get('asset-dialog').open,false);assert.match(text(get('status')),/scanner disabled/);
});

test('empty timeframe selection stays in modal and sends no mutation; cancel sends no mutation',async()=>{
 const {context,get,requests}=setup(settings);
 await vm.runInContext("openAssetManager({symbol:'BTCUSD'})",context);
 const form=formFor(get);
 for(const input of descendants(form).filter(e=>e.tag==='input'&&e.value))input.checked=false;
 await submit(form);assert.match(text(form),/Choose at least one timeframe/);
 assert.equal(get('asset-dialog').open,true);assert.ok(!requests.some(r=>r.body));
 descendants(form).find(e=>e.textContent==='Cancel').onclick();
 assert.equal(get('asset-dialog').open,false);assert.ok(!requests.some(r=>r.body));
});

test('Kraken lower timeframe selection survives saving without changing CSV backtest intervals',async()=>{
 const lower={...asset,provider:'kraken',exchange:'Kraken',timeframes:['30m','15m','5m'],timeframe_providers:{}};
 const {context,get,requests}=setup({...settings,config:{...settings.config,assets:[lower]}});
 await vm.runInContext("openAssetManager({symbol:'kraken:Kraken:BTC/USD',timeframe:'5m'})",context);
 const form=formFor(get),selected=descendants(form).filter(e=>e.tag==='input'&&['5m','15m','30m'].includes(e.value));
 assert.deepEqual(selected.filter(e=>e.checked).map(e=>e.value),['30m','15m','5m']);
 await submit(form);
 assert.deepEqual(requests.find(r=>r.body?.action==='save').body.asset.timeframes,['30m','15m','5m']);
 assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(frames)',context)),['monthly','weekly','daily','4h','1h']);
});

test('new intraday choices remain opt-in for legacy assets',async()=>{
 const legacy={...asset};delete legacy.timeframes;
 const {context,get}=setup({...settings,config:{assets:[legacy]}});
 await vm.runInContext("openAssetManager({symbol:'BTCUSD'})",context);
 const selected=descendants(formFor(get)).filter(e=>e.tag==='input'&&vm.runInContext('assetFrames',context).includes(e.value));
 assert.deepEqual(selected.filter(e=>e.checked).map(e=>e.value),['monthly','weekly','daily','4h']);
});

test('strategy selections start from saved settings and save added and removed strategies with the timeframes',async()=>{
 const {context,get,requests}=setup(settings);
 await vm.runInContext("openAssetManager({symbol:'BTCUSD'})",context);
 const form=formFor(get),strategies=descendants(form).filter(e=>e.tag==='input'&&['rsi','pin-bars','bb-pin-bars','rsi-pb','ma-cross'].includes(e.value));
 assert.deepEqual(strategies.filter(i=>i.checked).map(i=>i.value),['rsi','bb-pin-bars']);
 for(const input of strategies)input.checked=['pin-bars','bb-pin-bars'].includes(input.value);
 await submit(form);
 const saved=requests.find(r=>r.body?.action==='save').body;
 assert.deepEqual(saved.asset.scan_strategies,['pin-bars','bb-pin-bars']);
 assert.deepEqual(saved.asset.timeframes,asset.timeframes);
 assert.deepEqual(saved.asset.timeframe_providers,asset.timeframe_providers);
 assert.equal(saved.asset.enabled,true);
});

test('legacy assets show default strategies; empty strategy selection sends no mutation',async()=>{
 const legacy={...asset};delete legacy.scan_strategies;
 const {context,get,requests}=setup({...settings,config:{...settings.config,assets:[legacy]}});
 await vm.runInContext("openAssetManager({symbol:'BTCUSD'})",context);
 const form=formFor(get),strategies=descendants(form).filter(e=>e.tag==='input'&&['rsi','pin-bars','bb-pin-bars','rsi-pb','ma-cross'].includes(e.value));
 assert.deepEqual(strategies.filter(i=>i.checked).map(i=>i.value),['rsi','pin-bars','rsi-pb','ma-cross']);
 for(const input of strategies)input.checked=false;
 await submit(form);
 assert.match(text(form),/Choose at least one scan strategy/);
 assert.equal(get('asset-dialog').open,true);assert.ok(!requests.some(r=>r.body));
});

test('revision conflicts preserve edited controls and show the error inside the dialog',async()=>{
 const {context,get}=setup(settings,'Assets changed in another session. Reload before saving.');
 await vm.runInContext("openAssetManager({symbol:'BTCUSD'})",context);
 const form=formFor(get);descendants(form).find(e=>e.tag==='input').checked=false;
 await submit(form);assert.equal(get('asset-dialog').open,true);
 assert.match(text(form),/Assets changed in another session/);
 assert.equal(descendants(form).find(e=>e.tag==='input').checked,false);
 assert.equal(descendants(form).find(e=>e.textContent==='Save changes').disabled,false);
});

test('rotating weekly stock uses observed feed, persists market and reports a disabled draft on failed registration save',async()=>{
 const current={revision:1,config:{assets:[]},coverage:[{asset:'STOCK-AAPL',provider:'alpaca',symbol:'AAPL',exchange:'Alpaca-sip-split',timeframe:'weekly'}]};
 const {context,get,requests}=setup(current,'Unavailable feed');
 await vm.runInContext("openAssetManager({symbol:'alpaca:Alpaca-sip-split:AAPL'})",context);
 const form=formFor(get);assert.match(text(form),/permanent assets/);
 await submit(form);
 assert.equal(requests.find(r=>r.body?.action==='bulk').body.tickers,'STOCK-AAPL');
 const saved=requests.find(r=>r.body?.action==='save').body;
 assert.equal(saved.revision,2);assert.equal(saved.asset.market,'stock');assert.equal(saved.asset.provider,'alpaca');
 assert.match(text(form),/disabled draft was added/);
});

test('unmapped historical assets provide feed configuration instead of guessing a scanner asset',async()=>{
 const {context,get,requests}=setup(settings);
 await vm.runInContext("openAssetManager({symbol:'UNKNOWN'})",context);
 assert.match(text(get('asset-content')),/exact data feed/);assert.ok(!requests.some(r=>r.body));
});

test('rendered rows across all strategies and historical results open the asset manager',async()=>{
 const {context,get}=setup(settings);
 const base={symbol:'BTCUSD',timeframe:'4h',direction:'bullish',confirmed_at:1700014400000,candle_at:1700000000000,open:110,high:111,low:100,close:111,body:1,lower_wick:10,upper_wick:0,rules:{seed:'close'},source:'twelvedata:Binance:BTC/USD',strategy:'pin-bars',price1:100,price2:110,rsi1:30,rsi2:40};
 context.result={findings:[{id:'one',signal:base}],summary:[]};
 context.pinData={rules:{fast:8,slow:21,ratio:2,bb_period:20,bb_multiplier:2},signals:[base],coverage:[]};
 context.momentumData={signals:[{...base,strategy:'momentum',market:'crypto',entry_min:110,entry_max:111,stop:100,target:130,roc_pct:10,efficiency:.8,extension_atr:1,version:'test'}]};
 context.csvData={reports:[],report:{id:'csv',symbol:base.symbol,timeframe:base.timeframe,strategy:'pin-bars',signals:[base],start_at:base.confirmed_at,end_at:base.confirmed_at}};
 vm.runInContext("const originalRequest=request;request=async(path,body)=>path==='/api/signal-query'?(body.strategy==='rsi'?result:pinData):path.startsWith('/api/findings')?result:path.startsWith('/api/pin-bars')||path.startsWith('/api/bb-pin-bars')?pinData:path.startsWith('/api/momentum')?momentumData:path.startsWith('/api/csv-backtests')?csvData:originalRequest(path,body)",context);
 for(const call of ["strategyViews.live='rsi';findings('live')","strategyViews.backtest='rsi';findings('backtest')","strategyViews.live='pin-bars';pinBarFindings('pin-bars')","strategyViews.live='bb-pin-bars';pinBarFindings('bb-pin-bars')","strategyViews.live='momentum';momentumFindings('live')","strategyViews.backtest='momentum';momentumFindings('backtest')","csvBacktestFindings()"]){
  await vm.runInContext(call,context);
  const controls=descendants(get('content')).filter(e=>e.tag==='button'&&e.textContent==='Manage asset');
  assert.equal(controls.length,1,call);await controls[0].onclick();
  assert.equal(get('asset-dialog').open,true,call);assert.ok(formFor(get),call);get('asset-dialog').close();
 }
});

test('subscriber can request a catalogue forex pair without changing an asset or owner identity',async()=>{
 const {context,get}=setup(settings,null,true);
 context.colmexValue={revision:3,symbols:['EURUSD'],feed:{status:'collecting',updated_at:Date.now()/1000,catalogue:[{symbol:'EURUSD',export_supported:true,forex:true},{symbol:'GBPUSD',export_supported:true,forex:true},{symbol:'SPX500#',export_supported:true}],terminal:{assets:[]}},coverage:[]};
 context.savedRequests=[];
 vm.runInContext("request=async(path,body)=>{if(body)savedRequests.push({path,body});return colmexValue}",context);
 await vm.runInContext("loadColmexRequests(document.getElementById('content'))",context);
 const all=descendants(get('content')),form=all.find(e=>e.tag==='form'),inputs=all.filter(e=>e.tag==='input');
 assert.equal(inputs.length,2);inputs[1].checked=true;
 await submit(form);
 const saved=context.savedRequests[0];assert.equal(saved.path,'/api/colmex');
 assert.deepEqual(JSON.parse(JSON.stringify(saved.body)),{action:'set',revision:3,symbols:['EURUSD','GBPUSD']});
 assert.match(text(get('content')),/does not mean candles are ready/);
});

test('stale Colmex catalogue allows existing pair removal but hides new pair choices',async()=>{
 const {context,get}=setup(settings,null,true);
 context.colmexValue={revision:1,symbols:['EURUSD'],feed:{status:'collecting',updated_at:0,catalogue:[{symbol:'GBPUSD',export_supported:true,forex:true}]}};
 vm.runInContext('request=async()=>colmexValue',context);
 await vm.runInContext("loadColmexRequests(document.getElementById('content'))",context);
 assert.equal(descendants(get('content')).filter(e=>e.tag==='input').length,1);
 assert.match(text(get('content')),/unavailable or stale/);
});

test('portfolio save failures stay beside Save and preserve edited timeframes',async()=>{
 const {context,get,requests}=setup(settings,'Operation rejected; reload and retry');
 await vm.runInContext('loadAssets()',context);
 const all=descendants(get('content')),save=all.find(e=>e.textContent==='Save asset');
 all.find(e=>e.tag==='input'&&e.value==='1h').checked=true;
 const pending=save.onclick();assert.equal(save.disabled,true);assert.equal(save.textContent,'Saving…');
 await save.onclick();await pending;
 assert.equal(requests.filter(r=>r.body?.action==='save').length,1);
 assert.ok(all.some(e=>e.attrs.role==='alert'&&e.textContent==='Operation rejected; reload and retry'));
 assert.equal(save.disabled,false);assert.equal(all.find(e=>e.value==='1h').checked,true);
});

test('Colmex rejects unsupported legacy selections locally and saves supported hourly frames',async()=>{
 const colmex={...asset,id:'SPX',provider:'colmex',symbol:'SPX500#',exchange:'Colmex-MT4',timeframes:['monthly','4h'],timeframe_providers:{}};
 const {context,get,requests}=setup({...settings,config:{assets:[colmex]}});
 await vm.runInContext('loadAssets()',context);
 const all=descendants(get('content')),save=all.find(e=>e.textContent==='Save asset');
 await save.onclick();assert.match(text(get('content')),/Unavailable Colmex timeframes.*monthly/);
 assert.ok(!requests.some(r=>r.body?.action==='save'));
 all.find(e=>e.value==='monthly').checked=false;all.find(e=>e.value==='1h').checked=true;
 await save.onclick();
 assert.deepEqual(requests.find(r=>r.body?.action==='save').body.asset.timeframes,['4h','1h']);
 const saved=descendants(get('content'));
 assert.ok(saved.some(e=>e.tag==='details'&&e.open));
 assert.ok(saved.some(e=>e.attrs.role==='alert'&&/SPX: saved.*awaiting scanner/.test(e.textContent)));
});


test('asset controls render while Colmex is pending, with its own loading state',async()=>{
 const {context,get}=setup(settings,null,true);
 context.fixture=settings;
 await vm.runInContext("request=async path=>path==='/api/assets'?fixture:new Promise(resolve=>{finishColmex=resolve;});loadAssets()",context);
 assert.ok(descendants(get('content')).some(e=>e.tag==='button'&&e.textContent==='Add tickers'));
 assert.match(text(get('content')),/Loading Colmex requests/);
 await vm.runInContext("finishColmex({symbols:[],feed:{}})",context);
 await new Promise(resolve=>setImmediate(resolve));
 assert.doesNotMatch(text(get('content')),/Loading Colmex requests/);
 assert.match(text(get('content')),/Feed unavailable or stale/);
});


test('Colmex starts and renders before a slow Assets response completes',async()=>{
 const {context,get}=setup(settings,null,'clerk');
 context.fixture=settings;
 vm.runInContext("var calls=[];request=async path=>{calls.push(path);return path==='/api/assets'?new Promise(resolve=>{finishAssets=resolve;}):{symbols:[],feed:{status:'collecting',updated_at:Date.now()/1000,catalogue:[]}}};var pendingAssets=loadAssets()",context);
 await new Promise(resolve=>setImmediate(resolve));
 assert.deepEqual(JSON.parse(vm.runInContext('JSON.stringify(calls)',context)),['/api/colmex?view=requests','/api/assets']);
 assert.match(text(get('content')),/Terminal connected/);
 assert.match(text(get('content')),/Loading assets/);
 assert.ok(descendants(get('content')).some(e=>e.textContent==='Save my requested pairs'));
 await vm.runInContext('finishAssets(fixture);pendingAssets',context);
 assert.ok(descendants(get('content')).some(e=>e.textContent==='Add tickers'));
 assert.match(text(get('content')),/Terminal connected/);
});

test('grouped RSI rows expand individual actions and survive tab changes without selecting nested rows',async()=>{
 const {context,get}=setup(settings);
 context.fixture={findings:Array.from({length:3},(_,i)=>({id:'comparison-'+i,signal:{symbol:'NEAR/USD',timeframe:'1h',direction:'bearish',pivot2:1000,confirmed_at:2000,pivot1:i,price1:3+i,price2:3,rsi1:60+i,rsi2:85,divergence_type:i===2?'hidden':null}})),summary:[],has_more:false};
 context.inspected=[];
 vm.runInContext("request=async()=>fixture;openCandle=(source,id)=>inspected.push(id);strategyViews.live='rsi'",context);
 await vm.runInContext("findings('live')",context);
 let all=descendants(get('content'));
 const more=all.find(e=>e.tag==='button'&&e.textContent==='Show more');assert.ok(more);assert.equal(more.attrs['aria-expanded'],'false');
 const extra=all.filter(e=>e.className==='signal-row-extra');assert.ok(extra.every(e=>e.hidden));more.onclick();assert.equal(more.textContent,'Show less');assert.ok(extra.every(e=>!e.hidden));
 more.onclick();assert.equal(more.attrs['aria-expanded'],'false');assert.ok(extra.every(e=>e.hidden));more.onclick();
 assert.equal(all.filter(e=>e.tag==='button'&&e.textContent==='Inspect candles').length,1);
 const detail=all.find(e=>e.tag==='details'&&text(e).includes('3 reference comparisons'));
 assert.ok(detail);assert.match(text(get('content')),/BEARISH · Regular \+ Hidden/);detail.open=true;detail.ontoggle();assert.match(text(detail),/BEARISH · Hidden/);assert.match(text(detail),/BEARISH · Regular/);
 all=descendants(get('content'));
 const inspect=all.filter(e=>e.tag==='button'&&e.textContent==='Inspect candles');assert.equal(inspect.length,4);
 for(const control of inspect)control.onclick();assert.deepEqual(Array.from(context.inspected),['comparison-0','comparison-1','comparison-2','comparison-0']);
 all.find(e=>e.tag==='button'&&e.textContent==='Coverage summary').onclick();
 all.find(e=>e.tag==='button'&&e.textContent==='Finding details').onclick();
 assert.equal(descendants(get('content')).filter(e=>e.dataset.findingId).length,1);
});
