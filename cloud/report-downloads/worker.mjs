// Signed URLs are bearer credentials. Never log request URLs or signatures.
const encoder = new TextEncoder()
const missing = () => new Response("Unavailable", {status: 404, headers: {"Cache-Control":"no-store"}})

export default {
  async fetch(request, env) {
    const url = new URL(request.url)
    const match = /^\/([a-f0-9]{64})\/([a-z0-9-]+\.(?:pdf|html))$/.exec(url.pathname)
    const exp = url.searchParams.get("e")
    const write = request.method === "PUT"
    const sig = write ? request.headers.get("X-Report-Signature") : url.searchParams.get("s")
    const now = Math.floor(Date.now()/1000)
    if (!match || !env.REPORT_SIGNING_KEY || !["PUT","GET","HEAD"].includes(request.method) ||
        !/^\d{10}$/.test(exp || "") || +exp <= now || +exp > now + (write ? 600 : 31*86400) ||
        !/^[0-9a-f]{64}$/.test(sig || "")) return missing()
    const key = await crypto.subtle.importKey("raw", encoder.encode(env.REPORT_SIGNING_KEY),
      {name:"HMAC",hash:"SHA-256"}, false, ["verify"])
    const bytes = Uint8Array.from(sig.match(/../g), x => parseInt(x,16))
    const data = encoder.encode([write ? "PUT" : "GET", url.pathname, exp].join("\n"))
    if (!await crypto.subtle.verify("HMAC",key,bytes,data)) return missing()
    const objectKey = url.pathname.slice(1)
    const html = match[2].endsWith(".html")
    const mime = html ? "text/html" : "application/pdf"
    if (write) {
      if (!request.body || request.headers.get("Content-Type") !== mime) return missing()
      await env.REPORTS.put(objectKey, request.body, {sha256:match[1]})
      return new Response(null,{status:204})
    }
    const head = request.method === "HEAD"
    const file = head ? await env.REPORTS.head(objectKey) : await env.REPORTS.get(objectKey)
    if (!file) return missing()
    return new Response(head ? null : file.body,{headers:{
      "Content-Type":html ? "text/html; charset=utf-8" : mime, "Content-Length":String(file.size),
      "Content-Disposition":html ? "inline" : 'attachment; filename="'+match[2]+'"',
      "X-Robots-Tag":"noindex, nofollow, noarchive",
      "Content-Security-Policy":"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
      "Cache-Control":"private, no-store", "Referrer-Policy":"no-referrer",
      "X-Content-Type-Options":"nosniff"
    }})
  }
}
