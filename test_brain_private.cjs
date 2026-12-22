// Run the actual Logs page offline with a fixture Clerk session.
const {chromium}=require('playwright');
const fs=require('node:fs'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome'});
 try{
  const page=await browser.newPage({viewport:{width:1050,height:800}});
  page.setDefaultTimeout(5000);
  const errors=[];
  page.on('pageerror',err=>errors.push(err.message));
  await page.route('**/*',route=>{
   const path=new URL(route.request().url()).pathname;
   if(path==='/logs')return route.fulfill({contentType:'text/html',body:fs.readFileSync('web/index.html')});
   if(path==='/web/config.js')return route.fulfill({contentType:'text/javascript',body:"window.DASHBOARD_CONFIG={authProvider:'clerk'}"});
   if(path==='/web/clerk-session.js')return route.fulfill({contentType:'text/javascript',body:`
    window.createClerkDashboard=async(config,{onReady})=>onReady({signedIn:()=>true,request:async(path)=>{
      if(path==='/api/brain-my-review'){
       if(window.denied)throw Error('Forbidden');
       return {days:[
        {day:'2026-12-24',status:'feedback',good:2,bad:1,pending:1,agreement:1,
         candidates:[{signal:'DEMO · 1h · bullish',vote:'Good',shown:4,version:'v2',at:'2026-12-24T10:02:00Z',review:'consider promotion'}]},
        {day:'2026-12-23',status:'no votes'},{day:'2026-12-22',status:'unavailable'},
        {day:'2026-12-21',status:'outside coverage'}]};
      }
      return {rows:[{event:'telegram-delivered',occurred:1700000000,details:JSON.stringify({brain_signal_id:'id',brain_score:5,brain_status:'pending'})}]};
    }})`});
   if(['/web/style.css','/web/app.js'].includes(path))return route.fulfill({path:'.'+path});
   return route.abort();
  });
  await page.goto('https://fixture.invalid/logs');
  await page.getByText('Good · 4/10').waitFor();
  await page.getByText('Brain · 5/10 · provisional').waitFor();
  await page.getByText('Provisional 5').waitFor();
  await page.setViewportSize({width:390,height:840});
  assert.ok(await page.locator('.brain-review').evaluate(el=>el.scrollWidth<=el.clientWidth));
  for(const [date,label] of [['23','No recorded vote changes.'],['22','No verified coverage'],['21','Before feedback activation']]){
   await page.getByLabel('Israel review date').selectOption('2026-12-'+date);
   await page.getByText(label).waitFor();
   assert.equal(await page.getByText('Good · 4/10').count(),0);
  }
  await page.evaluate(()=>window.denied=true);
  await page.getByText('Refresh review').click();
  await page.locator('.brain-review').waitFor({state:'hidden'});
  assert.deepEqual(errors,[]);
  console.log('Private review passed on desktop and mobile');
 }finally{await browser.close()}
})().catch(err=>{console.error(err);process.exitCode=1});
