import { randomUUID, sign } from 'node:crypto';
import { open } from 'node:fs/promises';
import { verifyManifest } from './nightly-manifest.mjs';

const chunk = 16 * 1024 * 1024;

export function restrictedInbox(approved, signature, settings, send = fetch) {
  verifyManifest(approved, signature);
  const { environment, generation, artifacts } = JSON.parse(approved.text);
  const url = new URL(settings.NMEM_CONTROL_URL);
  if (url.protocol !== 'https:' || url.pathname !== '/control' || url.search || url.hash)
    throw new Error('Invalid Nightly control endpoint');
  url.pathname = '/inbox';
  async function invoke(key, operation, fields = {}, body) {
    const platform = Object.keys(artifacts).find(p =>
      key === 'nightly/' + generation + '/' + p + '/' + artifacts[p].sha256);
    if (!platform) throw new Error('Object outside approved Nightly manifest');
    const data = { manifest: approved.text, signature, platform, operation, ...fields };
    const payload = JSON.stringify({ action: 'inbox', data, environment, issued: Date.now() });
    const authorization = sign(null, Buffer.from(payload), settings.NMEM_PRODUCER_KEY_PEM).toString('base64');
    const proof = Buffer.from(JSON.stringify({ payload, authorization })).toString('base64');
    const response = await send(url, { method: 'POST', redirect: 'error', body,
      headers: { 'X-Nightly-Proof': proof, 'Content-Length': String(body?.length ?? 0) }, signal: AbortSignal.timeout(240000) });
    if (!response.ok) throw new Error('Nightly inbox ' + operation + ' failed: ' + response.status);
    return operation === 'get' ? response.body : response.json();
  }
  return {
    async head(key) {
      const { exists } = await invoke(key, 'head');
      if (exists === false) throw Object.assign(new Error('Missing'), { $metadata: { httpStatusCode: 404 } });
      if (exists !== true) throw new Error('Invalid inbox status');
    },
    get: key => invoke(key, 'get'),
    async put(key, path) {
      const session = randomUUID();
      const { uploadId } = await invoke(key, 'create', { session });
      const parts = [];
      try {
        const file = await open(path, 'r');
        try {
          const buffer = Buffer.alloc(chunk);
          for (;;) {
            let offset = 0;
            while (offset < chunk) {
              const { bytesRead } = await file.read(buffer, offset, chunk - offset);
              if (!bytesRead) break;
              offset += bytesRead;
            }
            if (!offset) break;
            parts.push(await invoke(key, 'part', { session, uploadId, part: parts.length + 1 },
              buffer.subarray(0, offset)));
          }
        } finally { await file.close(); }
        await invoke(key, 'complete', { session, uploadId, parts });
      } catch (error) {
        await invoke(key, 'abort', { session, uploadId }).catch(() => {});
        throw error;
      }
    },
  };
}
