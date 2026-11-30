import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {test} from 'node:test';

class Element {
 constructor(tag){this.tag=tag;this.children=[];this.dataset={};this.attributes={};this.textContent='';}
 append(...children){this.children.push(...children);}
 replaceChildren(...children){this.children=children;}
 setAttribute(key,value){this.attributes[key]=value;}
 addEventListener(){}
 showModal(){this.open=true;}
 close(){this.open=false;}
}
const descendants=e=>[e,...e.children.filter(c=>c instanceof Element).flatMap(descendants)];
const text=e=>[e.textContent,...e.children.map(c=>c instanceof Element?text(c):String(c))].join(' ');
const source=fs.readFileSync(new URL('./app.js',import.meta.url),'utf8');
function setup(data){
 const elements=new Map(),get=id=>{if(!elements.has(id))elements.set(id,new Element('div'));return elements.get(id);};
 const calls=[];
 const context=vm.createContext({window:{},document:{getElementById:get,createElement:tag=>new Element(tag),createTextNode:t=>t},sessionStorage:{getItem:()=>null},location:{pathname:'/logs'},fetch:async url=>{calls.push(url);return {ok:true,json:async()=>url.startsWith('/api/candle-patterns')?data:{rows:[]}};},URLSearchParams,AbortController,setTimeout,clearTimeout,Intl,Node:Element});
 vm.runInContext(source,context);
 return {context,get,calls};
}
const signal={strategy:'candle-patterns',symbol:'TEST',source:'csv:configured:TEST',timeframe:'1h',direction:'bullish',pattern_names:['Hammer','Bullish Engulfing'],stage:'candidate',setup_type:'reversal',confirmation_kind:'structure_break',confirmation_level:111,invalidation_level:98,atr:2,context:{trend:'bearish',ema_alignment:'bearish'},pattern_closed_at:1700000000000,candle_at:1699996400000,confirmed_at:1700000000000,event_at:1700000000000,open:100,high:105,low:98,close:104,version:'test-v1'};
const data={signals:[signal,{...signal,stage:'confirmed',confirmation_at:1700003600000,event_at:1700003600000,confirmed_at:1700003600000,higher_timeframe_context:{timeframe:'4h',trend:'bearish'}}],rules:{},has_more:false,coverage:[{asset:'TEST',timeframe:'1h',provider:'csv',status:'scanned',candles:250,new_signals:2}],scanned_at:1700003600000};

test('named patterns display separate candidate/confirmed stages, frozen levels and higher-timeframe context',async()=>{
 const {context,get,calls}=setup(data);
 await vm.runInContext("strategyViews.live='candle-patterns';findings('live')",context);
 const output=text(get('content'));
 for(const expected of ['Hammer + Bullish Engulfing','Candidate — awaiting confirmation','Structure break confirmed','Event time (Israel)','confirmation level: 111','invalidation level: 98','Prior trend: bearish','Higher timeframe: 4h · bearish','Higher timeframe: unavailable · unavailable','Candle Patterns coverage','dedicated Candle Patterns group only'])assert.ok(output.includes(expected),expected);
 assert.doesNotMatch(output,/EMA undefined|synced signals/);
 assert.ok(calls.includes('/api/candle-patterns?page=0'));
 const headers=descendants(get('content')).filter(e=>e.tag==='th').map(text);
 assert.ok(!headers.includes('Confirmed'));
});

test('new strategy is available live and opt-in per asset, without a CSV backtest choice',async()=>{
 const {context,get}=setup(data);
 for(const source of ['live','backtest']){
  const choices=vm.runInContext(`strategySelector('${source}').children[0].children.map(o=>o.value)`,context);
  assert.equal(choices.includes('candle-patterns'),source==='live');
 }
 const asset={id:'TEST',provider:'csv',enabled:true,timeframes:['1h']};
 context.request=async()=>({revision:1,config:{assets:[asset]},coverage:[]});
 await context.openAssetManager({symbol:'TEST'});
 const inputs=()=>descendants(get('asset-content')).filter(e=>e.tag==='input');
 assert.equal(inputs().find(e=>e.value==='candle-patterns').checked,false);
 asset.scan_strategies=['candle-patterns'];
 await context.openAssetManager({symbol:'TEST'});
 assert.equal(inputs().find(e=>e.value==='candle-patterns').checked,true);
 assert.equal(inputs().find(e=>e.value==='rsi').checked,false);
});

test('dedicated Telegram destination starts blank and saves only through owner group controls',async()=>{
 const {context,get}=setup(data),calls=[];
 context.request=async(path,body)=>{calls.push({path,body});return body?{revision:5,editable:true,routes:body.routes}:{revision:4,editable:true,routes:{general:'-111','other-signals':'-222'}};};
 await context.telegramRoutingControls(get('routes'),()=>true);
 const controls=descendants(get('routes'));
 const destination=controls.find(e=>e.attributes['aria-label']==='Candle Patterns — new group chat ID');
 assert.equal(destination.value,'');
 assert.match(text(get('routes')),/Leave its chat ID blank to disable delivery/);
 assert.match(text(get('routes')),/never use General, Other Signals, market groups or personal groups/);
 destination.value=' -100333 ';
 await controls.find(e=>e.textContent==='Save Telegram groups').onclick();
 assert.equal(calls[1].body.routes['candle-patterns'],'-100333');
 assert.equal(calls[1].body.routes.general,'-111');
 assert.equal(calls[1].body.routes['other-signals'],'-222');
 assert.equal(calls[1].body.revision,4);
 const personalSource=source.slice(source.indexOf('async function personalTelegramControls('),source.indexOf('async function telegramRoutingControls('));
 assert.ok(!personalSource.includes('candle-patterns'));
});

test('stale candle-pattern response cannot replace another strategy view',async()=>{
 const {context,get}=setup(data);
 vm.runInContext("strategyViews.live='rsi'",context);
 await context.candlePatternFindings();
 assert.doesNotMatch(text(get('content')),/Hammer \+ Bullish Engulfing|Candle Patterns coverage/);
});
