import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash, generateKeyPairSync, webcrypto } from 'node:crypto';
import { approvedManifest, readback, signManifest, verifyManifest } from './nightly-manifest.mjs';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
const { privateKey, publicKey } = generateKeyPairSync('ed25519');
const pem = privateKey.export({ type: 'pkcs8', format: 'pem' });
const raw = Buffer.from(publicKey.export({ format: 'jwk' }).x, 'base64url');
const platforms = ['mac', 'mac_intel', 'win', 'linux-appimage', 'linux-deb', 'linux-rpm'];
const manifest = {
  source: 'a'.repeat(40), tools: 'b'.repeat(40), run: '12', attempt: 1, built: 123,
  base: '0.10.142', allocated: '20261221', generation: 3, version: '0.10.142-nightly.20261221.3',
  channel: 'nightly', environment: 'staging', origin: 'https://nightly.example.org',
  keySha256: hash(raw),
  artifacts: Object.fromEntries(platforms.map(p => [p, { size: 42, sha256: hash(p) }])),
};
const text = JSON.stringify(manifest);
const settings = {
  NMEM_NIGHTLY_ENVIRONMENT: 'staging', NMEM_NIGHTLY_ORIGIN: manifest.origin,
  NMEM_NIGHTLY_KEY: raw.toString('base64'), NMEM_APPROVED_MANIFEST_SHA256: hash(text),
};

test('signs the exact qualified bytes and interoperates with Worker WebCrypto', async () => {
  const approved = approvedManifest(text + '\n', settings);
  const signature = signManifest(approved, pem);
  const key = await webcrypto.subtle.importKey('raw', raw, 'Ed25519', false, ['verify']);
  assert.ok(await webcrypto.subtle.verify('Ed25519', key, Buffer.from(signature, 'base64'), Buffer.from(text)));
  verifyManifest(approved, signature);
  assert.throws(() => verifyManifest(approved, signature.slice(0, -2)), /base64/);
  const changed = text.replace('"attempt":1', '"attempt":2');
  assert.throws(() => approvedManifest(changed, settings), /approval digest/);
  const other = approvedManifest(changed, { ...settings, NMEM_APPROVED_MANIFEST_SHA256: hash(changed) });
  assert.throws(() => verifyManifest(other, signature), /signature/);
  const wrong = generateKeyPairSync('ed25519').privateKey.export({ type: 'pkcs8', format: 'pem' });
  assert.throws(() => signManifest(approved, wrong), /signing key/);
});

test('rejects inconsistent identities and incomplete or malformed six-platform sets', () => {
  const { win, ...partial } = manifest.artifacts;
  for (const patch of [
    { environment: 'production' }, { origin: 'https://other.example.org' }, { keySha256: hash('other') },
    { generation: 4 }, { channel: 'stable' }, { tools: 'main' }, { artifacts: partial },
    { artifacts: { ...partial, extra: win } }, { artifacts: { ...partial, win: { ...win, size: 0 } } },
  ]) {
    const changed = JSON.stringify({ ...manifest, ...patch });
    assert.throws(() => approvedManifest(changed, {
      ...settings, NMEM_APPROVED_MANIFEST_SHA256: hash(changed),
    }), /Invalid Nightly/);
  }
});

test('readback binds fresh no-store response to the approved signed manifest', async () => {
  const approved = approvedManifest(text, settings);
  const signature = signManifest(approved, pem);
  const fetcher = (patch, cache = 'no-store') => async (url, options) => {
    assert.equal(options.redirect, 'error');
    assert.equal(new URL(url).origin, manifest.origin);
    const request_id = new URL(url).searchParams.get('request_id');
    assert.ok(request_id);
    return Response.json({ request_id, manifest: text, signature, ...patch },
      { headers: { 'Cache-Control': cache } });
  };
  await readback(approved, fetcher({}));
  await assert.rejects(readback(approved, fetcher({ request_id: 'stale' })), /identity/);
  await assert.rejects(readback(approved, fetcher({ manifest: text + ' ' })), /identity/);
  await assert.rejects(readback(approved, fetcher({ signature: Buffer.alloc(64).toString('base64') })), /signature/);
  await assert.rejects(readback(approved, fetcher({}, 'public')), /response/);
  await assert.rejects(readback(approved, fetcher({ extra: 'x'.repeat(32768) })), /size/);
});
