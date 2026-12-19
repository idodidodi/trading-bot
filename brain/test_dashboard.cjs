// Run with Playwright and Chrome installed. All browser requests stay in the fixture.
const { chromium } = require('playwright');
const assert = require('node:assert/strict');
const path = require('node:path');

(async () => {
  const browser = await chromium.launch({channel:'chrome'});
  try {
    const page = await browser.newPage({viewport:{width:375,height:820}});
    page.setDefaultTimeout(4000);
    const errors = [];
    page.on('pageerror', e => errors.push(e.message));
    await page.route('**/*', route => {
      const file = new URL(route.request().url()).pathname;
      if (file === '/web/config.js') return route.fulfill({body:'',contentType:'text/javascript'});
      if (file === '/web/clerk-session.js') return route.fulfill({contentType:'text/javascript',body:`
        const period = {rated:5, skipped:0, invalidated:0, rho:null, warnings:[],
          levels:{2:{shown:5,good:5,bad:0}}, questions:[{stars:2,count:5,total:5,
          choice:'good', side:'bullish',strategy:'pin-bars',frame:'1h',examples:[],proposed_stars:3}]};
        window.calls = [];
        window.createClerkDashboard = async () => ({signedIn:()=>true,request:async (url,body)=>{
          if(url!=='/api/brain-feedback') throw Error('Wrong route');
          window.calls.push(body);
          if(body.action==='list')return {review:{end:'2026-12-14',summary:{v1:{week:period,previous:period}}},
            cards:[{rating:{source:'TEST',direction:'bullish',timeframe:'1h',strategy:'pin-bars',
              occurred_at:1000000,stars:2,reason:'pin-bars'},note:'',display:'mine',revision:'0'}]};
          if(window.fail) throw Error('Stale');
          return {...body,revision:String(Number(body.revision)+1),note:body.choice==='clear'?'':body.note};
        }});
      `});
      if (!['/index.html','/feedback.js','/feedback.css'].includes(file)) return route.abort();
      return route.fulfill({path:path.join(__dirname,'dashboard',file)});
    });
    await page.goto('https://fixture.invalid/index.html');
    await page.locator('input').fill('setup note');
    for (const choice of ['Good','Bad','Clear']) {
      await page.getByRole('button',{name:choice}).click();
      await page.getByText(choice === 'Clear' ? 'Unrated' : 'Saved · '+choice.toLowerCase()).waitFor();
    }
    assert.equal(await page.locator('input').inputValue(),'');
    assert.deepEqual(await page.evaluate(()=>window.calls.slice(1).map(c=>c.revision)),['0','1','2']);
    await page.locator('summary').click();
    await page.getByText(/Would you consider/).first().waitFor();
    assert(await page.evaluate(()=>document.body.scrollWidth<=innerWidth));
    await page.evaluate(()=>{window.fail=true;});
    await page.getByRole('button',{name:'Bad'}).click();
    await page.getByText(/Could not confirm/).waitFor();
    assert.deepEqual(errors,[]);
    console.log('Personal rating browser checks passed');
  } finally {
    await browser.close();
  }
})().catch(error=>{console.error(error);process.exitCode=1;});
