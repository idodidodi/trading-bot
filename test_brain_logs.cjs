// Offline browser checks. Pass the local Companion working tree as argv[2].
const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
const companion=process.argv[2];
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try {
  const page=await browser.newPage();
  page.setDefaultTimeout(4000);
  await page.route('**/*',route=>route.abort());
  const app=fs.readFileSync('web/app.js','utf8');
  const helpers=app.split('\n').filter(x=>/^(const node=|function (button|displayTime|table)\()/.test(x)).join('\n');
  const logs=app.slice(app.indexOf('async function loadLogs()'),app.indexOf('function feedback('));
  await page.setContent('<main id="content"></main>');
  await page.addScriptTag({content:helpers+`
    const content=document.querySelector('main');
    const request=async path=>({rows:[4,6,null,5].map((score,i)=>({
      occurred:1700000000+i,event:'telegram-delivered',
      details:JSON.stringify({brain_signal_id:String(i),brain_score:score,...(i===0?{signal_alias:"C-4H-000123",parent_aliases:["C-4H-000122"]}:{})})
    }))});
    `+logs+'\nloadLogs()'});
  for(const label of ['C-4H-000123 · Parent ID: C-4H-000122 · Score · 4/10','Score · 6/10','Score · Unscored','Score · 5/10'])
    await page.getByText(label,{exact:true}).waitFor();
  const html=fs.readFileSync(companion+'/src/index.html','utf8');
  const fragment=html.split('id="signalLog">')[1].split('</section>')[0];
  const other=await browser.newPage();
  await other.route('**/*',route=>route.abort());
  other.setDefaultTimeout(4000);
  await other.setContent('<button data-tab="signalLog">Signals</button><section id="signalLog">'+fragment+'</section>');
  const {report}=require(companion+'/src/signal-log.cjs');
  const raw={aliases:{id0:{signalAlias:"C-4H-000123",parentAliases:["C-4H-000122"]}},assets:[],groups:[],routes:[],direct:[],tracks:[],volume:[],
    regular:[6,4,null].map((score,i)=>['NEARUSD',1700000000000-i,'bullish','rsi','1h','detected',null,'id'+i,score])};
  await other.evaluate(value=>{window.companion={call:async cmd=>{
    if(cmd!=='signalLog')throw Error('Unexpected command');return value;
  }}},report(raw,{}, {},{},''));
  await other.addScriptTag({path:companion+'/src/signal-log.js'});
  await other.click('#logRefresh');
  await other.getByRole('columnheader',{name:'Score',exact:true}).waitFor();
  assert.equal(await other.getByText('Brain',{exact:true}).count(),0);
  await other.getByText('6/10',{exact:true}).waitFor();
  assert.deepEqual(await other.locator('#logRows tbody tr td:nth-child(4) span').allTextContents(),['6/10','4/10','—']);
  await other.getByText('C-4H-000123 · Parent ID: C-4H-000122').waitFor();
  console.log('Both log renderers passed');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
