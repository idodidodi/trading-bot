import test from 'node:test'
import assert from 'node:assert/strict'
import {execFileSync} from 'node:child_process'
import {fileURLToPath} from 'node:url'
import gateway from './public/_worker.js'
import worker from '../report-downloads/worker.mjs'

test('Pages forwards signed upload and download to the original Worker and rejects altered links',async()=>{
  const secret='test-only-'.repeat(5)
  const [read,[write,sig]]=JSON.parse(execFileSync('python3',['-c',`
import json,time,report_channels as c
args=('sample.pdf',b'%PDF-test')
print(json.dumps([c.link(*args,time.time()),c.signed(*args,'PUT',int(time.time())+120)]))
`],{cwd:fileURLToPath(new URL('../../',import.meta.url)),
    env:{...process.env,REPORT_PAGES_GATEWAY:'true',REPORT_SIGNING_KEY:secret}}))
  assert.equal(new URL(read).hostname,'family-periodic-reports.pages.dev')
  let bytes
  const storage={put:async(k,stream)=>{bytes=await new Response(stream).text()},
    get:async()=>({body:bytes,size:bytes.length}),head:async()=>({size:bytes.length})}
  const env={DOWNLOADS:{fetch:req=>worker.fetch(req,{REPORT_SIGNING_KEY:secret,REPORTS:storage})}}
  const send=(url,opts)=>gateway.fetch(new Request(url,opts),env)
  assert.equal((await send(write,{method:'PUT',headers:{'X-Report-Signature':sig,
    'Content-Type':'application/pdf'},body:'%PDF-test'})).status,204)
  assert.equal((await send(read,{method:'HEAD'})).headers.get('Content-Length'),'9')
  assert.equal(await (await send(read)).text(),'%PDF-test')
  assert.equal((await send(read.replace('sample.pdf','other.pdf'))).status,404)
  assert.equal((await send(read.split('?')[0])).status,404)
})
