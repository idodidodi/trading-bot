import test from 'node:test'
import {execFileSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import assert from 'node:assert/strict'
import {createHash,createHmac} from 'node:crypto'
import worker from './worker.mjs'

test('signed upload, download, verification, tampering, expiry and method separation',async()=>{
  const secret='x'.repeat(32), pdf='%PDF-1.4'
  const path='/'+createHash('sha256').update(pdf).digest('hex')+'/stocks.pdf'
  const origin='https://example.org'+path, exp=Math.floor(Date.now()/1000)+120
  const sign=(method,e)=>createHmac('sha256',secret).update([method,path,e].join('\n')).digest('hex')
  const url=e=>origin+'?e='+e+'&s='+sign('GET',e)
  let file
  const env={REPORT_SIGNING_KEY:secret,REPORTS:{
    put:async(k,body,options)=>{
      assert.equal(options.sha256,path.split('/')[1])
      file={body:await new Response(body).text(),size:pdf.length}
    },head:async()=>file,get:async()=>file}}
  const request=(u,options)=>worker.fetch(new Request(u,options),env)
  const put=sig=>request(origin+'?e='+exp,{method:'PUT',headers:{'Content-Type':'application/pdf',
    'X-Report-Signature':sig},body:pdf})
  assert.equal((await put(sign('GET',exp))).status,404)
  assert.equal((await put(sign('PUT',exp))).status,204)
  assert.equal(await (await request(url(exp))).text(),pdf)
  assert.equal((await request(url(exp),{method:'HEAD'})).headers.get('Content-Length'),String(pdf.length))
  for(const u of [origin,url(exp-200),url(exp).replace('stocks','other'),url(exp)+'0'])
    assert.equal((await request(u)).status,404)
})

test('Python report URLs work with the deployed Worker protocol',async()=>{
  const source = `
import json,time,report_channels as c
name='custom-stocks-daily-2026-12-11-pin-bars-bullish.pdf'
data=b'%PDF-example'
print(json.dumps([c.link(name,data,time.time()),c.signed(name,data,'PUT',int(time.time())+300)]))
`
  const secret='test-secret-'.repeat(4)
  const [read,[write,sig]]=JSON.parse(execFileSync('python3',['-c',source],{
    cwd:fileURLToPath(new URL('../../',import.meta.url)),env:{...process.env,REPORT_SIGNING_KEY:secret}}))
  let storedKey
  const env={REPORT_SIGNING_KEY:secret,REPORTS:{
    put:async key=>{storedKey=key},get:async key=>key===storedKey?{body:'%PDF-example',size:12}:null}}
  const response=await worker.fetch(new Request(write,{method:'PUT',body:'%PDF-example',
    headers:{'X-Report-Signature':sig,'Content-Type':'application/pdf'}}),env)
  assert.equal(response.status,204)
  assert.equal(await (await worker.fetch(new Request(read),env)).text(),'%PDF-example')
})

test('signed HTML is inline and the signature cannot be reused for PDF',async()=>{
  const key='test-secret'.repeat(4), html='<!doctype html><title>Daily report</title>'
  const path='/'+createHash('sha256').update(html).digest('hex')+'/sp500-daily.html'
  const exp=Math.floor(Date.now()/1000)+120
  const sign=method=>createHmac('sha256',key).update([method,path,exp].join('\n')).digest('hex')
  const url='https://example.org'+path+'?e='+exp
  let saved
  const env={REPORT_SIGNING_KEY:key,REPORTS:{
    put:async(k,b)=>{saved=await new Response(b).text()},
    get:async()=>({body:saved,size:saved.length})}}
  const put=mime=>worker.fetch(new Request(url,{method:'PUT',body:html,
    headers:{'Content-Type':mime,'X-Report-Signature':sign('PUT')}}),env)
  assert.equal((await put('application/pdf')).status,404)
  assert.equal((await put('text/html')).status,204)
  const link=url+'&s='+sign('GET')
  const response=await worker.fetch(new Request(link),env)
  assert.equal(response.headers.get('Content-Disposition'),'inline')
  assert.match(response.headers.get('Content-Type'),/^text\/html/)
  assert.equal(response.headers.get('Referrer-Policy'),'no-referrer')
  assert.equal(await response.text(),html)
  assert.equal((await worker.fetch(new Request(link.replace('.html','.pdf')),env)).status,404)
})
