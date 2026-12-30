// Only the private producer binding can allocate, stage or publish.
// The gateway has no serving bucket or database access.
const platforms = ['mac', 'mac_intel', 'win', 'linux-appimage', 'linux-deb', 'linux-rpm'];
const chunk = 16 * 1024 * 1024;
const decode = text => Uint8Array.from(atob(text), c => c.charCodeAt(0));
const reject = status => new Response(null, {status, headers: {'Cache-Control': 'no-store'}});
const json = value => Response.json(value, {headers: {'Cache-Control': 'no-store'}});

async function valid(binding, text, signature) {
  const key = await crypto.subtle.importKey('raw', decode(await binding.get()), 'Ed25519', false, ['verify']);
  return crypto.subtle.verify('Ed25519', key, decode(signature), new TextEncoder().encode(text));
}

async function authenticate(request, env, upload) {
  const raw = upload ? new TextDecoder().decode(decode(request.headers.get('X-Nightly-Proof'))) :
    await request.text();
  const {payload, authorization} = JSON.parse(raw);
  if (typeof payload !== 'string' || !await valid(env.PRODUCER_KEY, payload, authorization)) return;
  const message = JSON.parse(payload);
  if (message.environment !== env.ENVIRONMENT || !Number.isSafeInteger(message.issued) ||
      Math.abs(Date.now() - message.issued) > 60000) return;
  if (!upload) return ['allocate', 'stage', 'publish'].includes(message.action) ? {raw} : undefined;
  if (message.action !== 'inbox') return;
  const data = message.data;
  if (!await valid(env.PUBLIC_KEY, data.manifest, data.signature)) return;
  const m = JSON.parse(data.manifest);
  if (m.channel !== 'nightly' || m.environment !== env.ENVIRONMENT || m.origin !== env.ORIGIN ||
      !Number.isSafeInteger(m.generation) || m.generation < 1 ||
      !platforms.includes(data.platform) || Object.keys(m.artifacts).length !== platforms.length ||
      !platforms.every(p => /^[0-9a-f]{64}$/.test(m.artifacts[p]?.sha256) &&
        Number.isSafeInteger(m.artifacts[p].size) && m.artifacts[p].size > 0)) return;
  const {size, sha256} = m.artifacts[data.platform];
  return {data, size, sha256, key: 'nightly/' + m.generation + '/' + data.platform + '/' + sha256};
}

async function inbox(request, bucket, {data, key, size, sha256}) {
  const {operation, session, uploadId, part, parts} = data;
  if (operation === 'head') return json({exists: !!await bucket.head(key)});
  if (operation === 'get') {
    const object = await bucket.get(key);
    return object ? new Response(object.body, {headers: {'Cache-Control': 'no-store'}}) : reject(404);
  }
  if (!/^[a-f0-9-]{36}$/.test(session)) return reject(400);
  const temp = 'incoming/' + session + '/' + key;
  if (operation === 'create') {
    if (await bucket.head(key)) return reject(409);
    return json({uploadId: (await bucket.createMultipartUpload(temp)).uploadId});
  }
  if (!uploadId) return reject(400);
  const upload = bucket.resumeMultipartUpload(temp, uploadId);
  const count = Math.ceil(size / chunk);
  if (operation === 'abort') {
    await upload.abort();
    return json({aborted: true});
  }
  if (operation === 'part') {
    if (!Number.isSafeInteger(part) || part < 1 || part > count ||
        Number(request.headers.get('Content-Length')) !== Math.min(chunk, size - (part-1)*chunk))
      return reject(400);
    return json(await upload.uploadPart(part, request.body));
  }
  if (operation !== 'complete' || !Array.isArray(parts) || parts.length !== count ||
      !parts.every((entry, i) => entry.partNumber === i + 1 && typeof entry.etag === 'string'))
    return reject(400);
  await upload.complete(parts);
  try {
    const object = await bucket.get(temp);
    if (object?.size !== size) return reject(409);
    // R2 verifies the entire stream before committing the immutable inbox object.
    const saved = await bucket.put(key, object.body, {sha256, onlyIf: {etagDoesNotMatch: '*'}});
    return saved ? json({key}) : reject(409);
  } finally {
    await bucket.delete(temp);
  }
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    const upload = url.pathname === '/inbox';
    if (url.protocol !== 'https:' || request.method !== 'POST' ||
        (!upload && url.pathname !== '/control') || url.search) return reject(404);
    const length = Number(request.headers.get('Content-Length'));
    if (!Number.isSafeInteger(length) || length < 0 || length > (upload ? chunk : 32768) ||
        (!upload && !length) || request.headers.has('Content-Encoding')) return reject(413);
    if (!(await env.LIMIT.limit({key: request.headers.get('CF-Connecting-IP') || 'unknown'})).success)
      return reject(429);
    let auth;
    try { auth = await authenticate(request, env, upload); } catch { return reject(403); }
    if (!auth) return reject(403);
    if (upload) return inbox(request, env.INBOX, auth);
    return env.PRODUCER.fetch('https://producer.internal/control', {method: 'POST', body: auth.raw});
  },
};
