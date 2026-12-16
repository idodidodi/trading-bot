import {test} from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPair,SignJWT} from 'jose';
import {gateway} from './gateway.mjs';

const env={ISSUER:'https://issuer.invalid',ORIGIN:'https://dashboard.invalid',INSTALLATION:'fixture'};
const {privateKey,publicKey}=await generateKeyPair('RS256');
async function exercise({claims={},input={},operation='/api/assets',armFails=false,revoked=false}={}) {
  const token=await new SignJWT({sid:'sess_test',azp:env.ORIGIN,sub:'user_a',...claims})
    .setProtectedHeader({alg:'RS256'}).setIssuer(env.ISSUER).setIssuedAt().setNotBefore('0s')
    .setExpirationTime('1m').sign(privateKey);
  const body=JSON.stringify({installation:env.INSTALLATION,operation,input});
  const req=new Request('https://fixture.invalid/api/dashboard',{method:'POST',body,
    headers:{Origin:env.ORIGIN,Authorization:'Bearer '+token,'Content-Type':'application/json',
      'Content-Length':String(body.length)}});
  const calls=[];
  const response=await gateway(req,env,publicKey,async subject=>{
    calls.push(subject);
    return {result:{revision:1}};
  },async action=>{
    calls.push(action);
    if (armFails) throw Error();
  },async(sid,user)=>!revoked && sid==='sess_test' && user==='user_a');
  return [response.status,calls];
}
test('read without notification and write with recovery alarm',async()=>{
  assert.deepEqual(await exercise(),[200,['user_a']]);
  assert.deepEqual(await exercise({input:{action:'save'}}),[200,['arm','user_a','changed']]);
  assert.deepEqual(await exercise({input:{action:'save'},armFails:true}),[503,['arm']]);
});
test('reject wrong party, pending sign-in and unrelated operations before DB access',async()=>{
  assert.deepEqual(await exercise({revoked:true,input:{action:'save'}}),[401,[]]);
  for (const claims of [{azp:'https://other.invalid'},{sts:'pending'},{sid:'bad'}])
    assert.deepEqual(await exercise({claims}),[401,[]]);
  assert.deepEqual(await exercise({operation:'/api/logs'}),[400,[]]);
});
test('unavailable Clerk never opens a database connection',async()=>{
 const token=await new SignJWT({sid:'sess_test',azp:env.ORIGIN,sub:'user_a'})
   .setProtectedHeader({alg:'RS256'}).setIssuer(env.ISSUER).setIssuedAt().setNotBefore('0s')
   .setExpirationTime('1m').sign(privateKey);
 const body=JSON.stringify({installation:env.INSTALLATION,operation:'/api/display',input:{}});
 const req=new Request('https://fixture.invalid/api/dashboard',{method:'POST',body,
   headers:{Origin:env.ORIGIN,Authorization:'Bearer '+token,'Content-Type':'application/json',
            'Content-Length':String(body.length)}});
 let accessed=false;
 const response=await gateway(req,env,publicKey,()=>{accessed=true;},null,async()=>{throw Error('offline');});
 assert.equal(response.status,503);
 assert.equal(accessed,false);
});
