import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash, generateKeyPairSync, sign } from 'node:crypto';
import { mkdtemp, writeFile, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { createRequire } from 'node:module';
import { restrictedInbox } from './nightly-inbox.mjs';
import { sha256Stream } from './nightly-release.mjs';

const { Miniflare } = createRequire(import.meta.url)('miniflare');
const raw = key => Buffer.from(key.export({ format: 'jwk' }).x, 'base64url').toString('base64');

test('scoped signed multipart upload, replay, private control and full object readback', async t => {
  const signer = generateKeyPairSync('ed25519');
  const producer = generateKeyPairSync('ed25519');
  const origin = 'https://nightly.example.org';
  const code = await readFile(new URL('../infra/nightly/gateway.mjs', import.meta.url), 'utf8');
  const runtime = new Miniflare({
    modules: true, compatibilityDate: '2026-05-01',
    script: code.replace('export default {', 'const gateway = {') + `
      export default {fetch(request, env) {
        return gateway.fetch(request, {...env, LIMIT: {limit: async () => ({success: true})},
          PRODUCER_KEY:{get:async()=>env.PRODUCER_RAW}, PUBLIC_KEY:{get:async()=>env.SIGNER_RAW},
          PRODUCER: {fetch:async()=>new Response("private")} });
      }};`,
    bindings: { ENVIRONMENT: 'production', ORIGIN: origin,
      PRODUCER_RAW: raw(producer.publicKey), SIGNER_RAW: raw(signer.publicKey) },
    r2Buckets: ['INBOX'],
  });
  t.after(() => runtime.dispose());
  const dir = await mkdtemp(join(tmpdir(), 'test-nightly-'));
  t.after(() => rm(dir, {recursive:true, force:true}));
  const file = join(dir, 'test.dmg');
  const bytes = Buffer.alloc(16 * 1024 * 1024 + 97, 42);
  await writeFile(file, bytes);
  const sha256 = createHash('sha256').update(bytes).digest('hex');
  const platforms = ['mac', 'mac_intel', 'win', 'linux-appimage', 'linux-deb', 'linux-rpm'];
  const artifacts = Object.fromEntries(platforms.map(p=>[p, {size: bytes.length, sha256}]));
  const text = JSON.stringify({generation: 3, channel: 'nightly', environment:'production', origin, artifacts});
  const signature = sign(null, Buffer.from(text), signer.privateKey).toString('base64');
  const url = 'https://control.example.org/control';
  const send = (target, init) => runtime.dispatchFetch(target.toString(), {
    ...init, headers: {'Content-Length': String(Buffer.byteLength(init.body ?? '')), ...init.headers},
  });
  const client = privateKey => restrictedInbox({text, publicKey: signer.publicKey}, signature,
    {NMEM_CONTROL_URL: url, NMEM_PRODUCER_KEY_PEM: privateKey}, send);
  const api = client(producer.privateKey);
  const key = 'nightly/3/mac/' + sha256;
  await assert.rejects(client(signer.privateKey).head(key), /403/);
  await assert.rejects(api.get('unlisted'), /outside/);
  await assert.rejects(api.head(key), /Missing/);
  await api.put(key, file);
  await api.head(key);
  assert.deepEqual(await sha256Stream(await api.get(key)), {size:bytes.length, sha256});
  await assert.rejects(api.put(key, file), /409/);
  assert.equal((await send(url,{method:'POST',body:'{}'})).status,403);
  const payload = JSON.stringify({environment:'production', action:'allocate', issued:Date.now()});
  const authorization = sign(null, Buffer.from(payload),producer.privateKey).toString('base64');
  const res = await send(url,{method:'POST',body:JSON.stringify({payload, authorization})});
  assert.equal(await res.text(),'private');
});
