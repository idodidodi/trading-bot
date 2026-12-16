import {jwtVerify} from 'jose';

const allowed = new Set(['assets','display','telegram-group-sound','near-alerts','telegram-alerts','telegram-routing',
  'chasing-settings','chasing-registration','crypto-auto-chase-settings'].map(x=>'/api/'+x));

export async function gateway(request, env, keys, query, notify, activeSession) {
  const origin = request.headers.get('Origin');
  const headers = {'Cache-Control':'no-store','Vary':'Origin'};
  const reject = (status,error) => Response.json({error},{headers,status});
  if (!origin || origin !== env.ORIGIN) return reject(403,'Origin denied');
  Object.assign(headers, {'Access-Control-Allow-Origin':origin,'Access-Control-Allow-Methods':'POST',
    'Access-Control-Allow-Headers':'Authorization, Content-Type','Access-Control-Max-Age':'600'});
  if (request.method === 'OPTIONS') return new Response(null,{headers,status:204});
  if (request.method !== 'POST' || request.headers.get('Content-Type') !== 'application/json')
    return reject(400,'Expected JSON');
  const length = Number(request.headers.get('Content-Length'));
  if (!(length>0 && length<=131072)) return reject(413,'Expected bounded request');
  let subject,sessionId;
  try {
    const token = /^Bearer (\S+)$/.exec(request.headers.get('Authorization'))?.[1];
    const {payload:p} = await jwtVerify(token,keys,{algorithms:['RS256'],issuer:env.ISSUER,
      requiredClaims:['iss','sid','sub','azp','exp','nbf','iat']});
    if (p.azp!==origin || p.sts==='pending' || p.aud!==undefined || p.iat>Date.now()/1000 ||
        !/^sess_\w+$/.test(p.sid) || !/^user_\w+$/.test(p.sub)) throw Error();
    subject=p.sub;sessionId=p.sid;
  } catch { return reject(401,'Session expired'); }
  const data=await request.json().catch(()=>null);
  if (!data || data.installation!==env.INSTALLATION || !allowed.has(data.operation) ||
      !data.input || typeof data.input!=='object' || Array.isArray(data.input))
    return reject(400,'Invalid configuration request');
  const write=Object.keys(data.input).length>0;
  try {
    if (!await activeSession(sessionId,subject))
      return reject(401,'Session unavailable or revoked');
    // Schedule a second wake before writing, covering loss of the post-commit signal.
    if (write) await notify('arm');
    const {version,result}=await query(subject,data.operation,data.input);
    if (write && !result.error) await notify('changed').catch(()=>{});
    return Response.json({...result,config_revision:version},{headers});
  } catch (e) {
    if (e.code==='42501') return reject(403,'Access denied');
    if (e.code==='P0001') return reject(409,'Invalid settings or stale revision. Reload and check the values.');
    return reject(503,'Configuration unavailable. Reload before retrying.');
  }
}
