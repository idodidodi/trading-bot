import {DurableObject} from 'cloudflare:workers';
import {createRemoteJWKSet} from 'jose';
import {neon} from '@neondatabase/serverless';
import {gateway} from './gateway.mjs';

export class Notifications extends DurableObject {
  async fetch(request) {
    if (request.method==='POST') {
      if (new URL(request.url).pathname==='/arm') {
        await this.ctx.storage.setAlarm(Date.now()+60000);
      } else this.broadcast();
      return new Response(null,{status:204});
    }
    const [client,server]=Object.values(new WebSocketPair());
    this.ctx.acceptWebSocket(server);
    return new Response(null,{status:101,webSocket:client});
  }
  broadcast() {
    for (const socket of this.ctx.getWebSockets()) {
      try { socket.send('changed'); } catch { socket.close(); }
    }
  }
  async alarm() { this.broadcast(); }
  webSocketMessage(ws) { ws.close(1008,'Receive only'); }
}

const issuers = new Map();
export default {
  async fetch(request, env) {
    const path=new URL(request.url).pathname;
    const room=env.NOTIFICATIONS.getByName(env.INSTALLATION);
    if (path==='/changes') {
      if (request.headers.get('Upgrade')!=='websocket' || !env.SYNC_SECRET ||
          env.SYNC_SECRET.length<32 || request.headers.get('Authorization')!=='Bearer '+env.SYNC_SECRET)
        return new Response(null,{status:403});
      return room.fetch(new Request('https://internal/socket',{headers:{Upgrade:'websocket'}}));
    }
    if (path!=='/api/dashboard') return new Response(null,{status:404});
    if (!issuers.has(env.ISSUER))
      issuers.set(env.ISSUER,createRemoteJWKSet(new URL(env.ISSUER+'/.well-known/jwks.json')));
    return gateway(request,env,issuers.get(env.ISSUER),async(subject,op,input)=>{
      const sql=neon(env.DATABASE_URL,{fetchOptions:{signal:AbortSignal.timeout(12000)}});
      const [row]=await sql`SELECT api_private.config_request(${env.ISSUER},${subject},
        ${env.INSTALLATION}::uuid,${op},${JSON.stringify(input)}::jsonb) AS answer`;
      return row.answer;
    },async event=>{
      const response=await room.fetch('https://internal/'+event,{method:'POST'});
      if (!response.ok) throw Error('Notification unavailable');
    },async(sid,subject)=>{
      if (!env.CLERK_SECRET_KEY) throw Error('Session verification unavailable');
      const response=await fetch('https://api.clerk.com/v1/sessions/'+encodeURIComponent(sid),{
        redirect:'error',cache:'no-store',signal:AbortSignal.timeout(5000),
        headers:{Authorization:'Bearer '+env.CLERK_SECRET_KEY}
      });
      if (response.status===404) return false;
      if (!response.ok) throw Error('Session verification unavailable');
      const session=await response.json();
      return session.id===sid && session.user_id===subject && session.status==='active';
    });
  }
};
