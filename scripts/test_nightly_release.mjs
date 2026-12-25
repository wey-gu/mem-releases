import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash, generateKeyPairSync } from 'node:crypto';
import { mkdirSync, mkdtempSync, readFileSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { Readable } from 'node:stream';
import {
  assembleReceipts,
  buildPrepareInput,
  formatGithubOutputs,
  inboxKey,
  manifestDigest,
  uploadInbox,
  verifyDownloads,
} from './nightly-release.mjs';

const hash = (bytes) => createHash('sha256').update(bytes).digest('hex');
const { publicKey } = generateKeyPairSync('ed25519');
const rawKey = Buffer.from(publicKey.export({ format: 'jwk' }).x, 'base64url');
const platforms = [
  ['mac', 'Nowledge Mem.dmg'],
  ['mac_intel', 'Nowledge Mem-x64.dmg'],
  ['win', 'Nowledge Mem-setup.exe'],
  ['linux-appimage', 'Nowledge Mem.AppImage'],
  ['linux-deb', 'Nowledge Mem.deb'],
  ['linux-rpm', 'Nowledge Mem.rpm'],
];

function makeFixture() {
  const dir = mkdtempSync(join(tmpdir(), 'nightly-release-test-'));
  const packagesDir = join(dir, 'packages');
  const receiptsDir = join(dir, 'receipts');
  mkdirSync(packagesDir);
  mkdirSync(receiptsDir);
  const candidate = {
    source: 'a'.repeat(40),
    tools: 'b'.repeat(40),
    run: '42',
    attempt: 1,
    built: 1797688351,
    base: '0.10.145',
    allocated: '20261225',
    generation: 7,
    version: '0.10.145-nightly.20261225.7',
    channel: 'nightly',
    environment: 'staging',
    origin: 'https://nightly.example.org',
    keySha256: hash(rawKey),
  };
  const artifacts = {};
  const payloadBytes = {};
  for (const [platform, filename] of platforms) {
    const bytes = Buffer.from(`nightly-payload-${platform}`);
    payloadBytes[platform] = bytes;
    const pDir = join(packagesDir, platform);
    mkdirSync(pDir);
    writeFileSync(join(pDir, filename), bytes);
    const sha256 = hash(bytes);
    artifacts[platform] = { size: bytes.length, sha256 };
    writeFileSync(join(receiptsDir, `receipt-${platform}.json`), JSON.stringify({
      platform,
      ...candidate,
      path: `/runner/original/${filename}`,
      size: bytes.length,
      sha256,
      desktop: candidate.version,
      server: candidate.version,
      cli: candidate.version,
      signed: true,
      installed: true,
      rollback: true,
      update: true,
    }));
  }
  const manifest = { ...candidate, artifacts };
  const manifestText = JSON.stringify(manifest);
  const settings = {
    NMEM_NIGHTLY_ENVIRONMENT: 'staging',
    NMEM_NIGHTLY_ORIGIN: candidate.origin,
    NMEM_NIGHTLY_KEY: rawKey.toString('base64'),
    NMEM_APPROVED_MANIFEST_SHA256: hash(manifestText),
  };
  return { dir, packagesDir, receiptsDir, candidate, manifest, manifestText, settings, payloadBytes };
}

test('buildPrepareInput and formatGithubOutputs enforce strict single-line schema', () => {
  const input = buildPrepareInput({
    source: 'a'.repeat(40),
    tools: 'b'.repeat(40),
    base: '0.10.145',
    run: '12345',
    attempt: '2',
  });
  assert.deepEqual(input, {
    source: 'a'.repeat(40),
    tools: 'b'.repeat(40),
    base: '0.10.145',
    run: '12345',
    channel: 'nightly',
    attempt: 2,
  });
  assert.throws(() => buildPrepareInput({ ...input, source: 'main' }), /40-hex/);
  assert.throws(() => buildPrepareInput({ ...input, base: '0.10.145-rc1' }), /X\.Y\.Z/);
  assert.throws(() => buildPrepareInput({ ...input, attempt: 0 }), /positive integer/);

  const candidate = { generation: 7, allocated: '20261225', base: '0.10.145' };
  const envMap = {
    NMEM_RELEASE_SOURCE: 'a'.repeat(40),
    NMEM_PRODUCER_EPOCH: '1797688351',
    NMEM_RELEASE_CHANNEL: 'nightly',
    NMEM_NIGHTLY_ENVIRONMENT: 'staging',
    NMEM_NIGHTLY_ORIGIN: 'https://nightly.example.org',
    NMEM_NIGHTLY_KEY: rawKey.toString('base64'),
    NMEM_NIGHTLY_VERSION: '0.10.145-nightly.20261225.7',
  };
  const out = formatGithubOutputs(candidate, envMap);
  assert.match(out, /^nmem_release_channel=nightly$/m);
  assert.match(out, /^generation=7$/m);
  assert.throws(() => formatGithubOutputs(candidate, { ...envMap, EXTRA: 'x' }), /unexpected build env/);
  assert.throws(() => formatGithubOutputs(candidate, { ...envMap, NMEM_NIGHTLY_ORIGIN: 'https://a\ninjected=1' }), /single line/);
});

test('assembleReceipts binds actual local package bytes to six independent receipts', async () => {
  const fx = makeFixture();
  try {
    const assembled = await assembleReceipts({
      candidate: fx.candidate,
      receiptsDir: fx.receiptsDir,
      packagesDir: fx.packagesDir,
    });
    assert.equal(Object.keys(assembled).length, 6);
    assert.equal(assembled.mac.sha256, fx.manifest.artifacts.mac.sha256);
    assert.equal(manifestDigest(`${fx.manifestText}\n`), fx.settings.NMEM_APPROVED_MANIFEST_SHA256);

    // Tamper one package byte -> fail closed.
    writeFileSync(join(fx.packagesDir, 'win', 'Nowledge Mem-setup.exe'), Buffer.from('tampered-payload-win'));
    await assert.rejects(
      assembleReceipts({ candidate: fx.candidate, receiptsDir: fx.receiptsDir, packagesDir: fx.packagesDir }),
      /size does not match|SHA-256 does not match/,
    );
  } finally {
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('uploadInbox uploads verified bytes, reuses identical resumes, and rejects mismatches', async () => {
  const fx = makeFixture();
  try {
    const store = new Map();
    const calls = { put: [], head: [] };
    const head = async (key) => {
      calls.head.push(key);
      if (!store.has(key)) throw { $metadata: { httpStatusCode: 404 } };
    };
    const get = async (key) => Readable.from([store.get(key)]);
    const put = async (key, filePath) => {
      calls.put.push(key);
      store.set(key, readFileSync(filePath));
    };

    const first = await uploadInbox({
      manifestText: fx.manifestText,
      settings: fx.settings,
      packagesDir: fx.packagesDir,
      head,
      get,
      put,
    });
    assert.equal(calls.put.length, 6);
    assert.equal(first.mac.action, 'uploaded');
    assert.equal(first.mac.key, inboxKey(7, 'mac', fx.manifest.artifacts.mac.sha256));

    // Resume with identical bytes already in inbox -> skips PutObject cleanly.
    const second = await uploadInbox({
      manifestText: fx.manifestText,
      settings: fx.settings,
      packagesDir: fx.packagesDir,
      head,
      get,
      put,
    });
    assert.equal(calls.put.length, 6);
    assert.equal(second.mac.action, 'reused');

    // Corrupt existing remote inbox bytes -> fail closed.
    store.set(first.win.key, Buffer.from('corrupt'));
    await assert.rejects(
      uploadInbox({ manifestText: fx.manifestText, settings: fx.settings, packagesDir: fx.packagesDir, head, get, put }),
      /differs from qualified artifact/,
    );
  } finally {
    rmSync(fx.dir, { recursive: true, force: true });
  }
});

test('verifyDownloads checks all six platform download URLs against signed size and SHA-256', async () => {
  const fx = makeFixture();
  try {
    const okFetcher = async (url, options) => {
      assert.equal(options.redirect, 'error');
      assert.equal(options.headers['x-nmem-installed-channel'], 'nightly');
      const platform = platforms.map(([p]) => p).find((p) => url.includes(`/${p}/`));
      return new Response(fx.payloadBytes[platform], { status: 200 });
    };
    const res = await verifyDownloads({ manifestText: fx.manifestText, settings: fx.settings, fetcher: okFetcher });
    assert.equal(Object.keys(res).length, 6);
    assert.equal(res['linux-rpm'].sha256, fx.manifest.artifacts['linux-rpm'].sha256);

    const badFetcher = async (url) => {
      if (url.includes('/win/')) return new Response(Buffer.from('wrong-bytes'), { status: 200 });
      const platform = platforms.map(([p]) => p).find((p) => url.includes(`/${p}/`));
      return new Response(fx.payloadBytes[platform], { status: 200 });
    };
    await assert.rejects(
      verifyDownloads({ manifestText: fx.manifestText, settings: fx.settings, fetcher: badFetcher }),
      /downloaded size|downloaded SHA-256/,
    );
  } finally {
    rmSync(fx.dir, { recursive: true, force: true });
  }
});
