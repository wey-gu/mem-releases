import test from 'node:test';
import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import { mkdtemp, readFile, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { buildDesktopUpdateManifest } from './build-desktop-update-manifest.mjs';
import { handleOperatorRequest } from './desktop-update-operator-worker.mjs';

const token = 'a'.repeat(32);
const baseEnv = {
  TARGET_ORIGIN: 'https://backbone-mem.nowledge.co',
  OPERATOR_NAME: 'hawkingrei',
  INVOCATION_NONCE: 'd'.repeat(64),
  EXPIRES_AT: '2999-01-01T00:00:00.000Z',
  DESKTOP_UPDATE_OPERATOR_TOKENS_STORE: {
    get: async () => JSON.stringify({ hawkingrei: token }),
  },
};

function request(body = { action: 'status' }, nonce = 'd'.repeat(64)) {
  return new Request('https://operator.invalid/invoke', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-Invocation-Nonce': nonce },
    body: JSON.stringify(body),
  });
}

test('uses the selected named operator without returning its credential', async () => {
  const fetcher = async (url, init) => {
    assert.equal(String(url), 'https://backbone-mem.nowledge.co/admin/desktop-updates');
    assert.equal(init.headers.Authorization, `Bearer ${token}`);
    return Response.json({ revision: 14, mode: 'stopped' });
  };
  const response = await handleOperatorRequest(request(), baseEnv, fetcher);
  assert.equal(response.status, 200);
  const text = await response.text();
  assert.doesNotMatch(text, new RegExp(token));
  assert.deepEqual(JSON.parse(text), { revision: 14, mode: 'stopped' });
});

test('the operator CLI keeps full preview state in its local output file only', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'desktop-operator-test-'));
  t.after(() => rm(dir, { force: true, recursive: true }));
  const output = join(dir, 'state.json');
  const state = {
    mode: 'stable', revision: 42, stable: { version: '1.1.0' },
    preview: { version: '1.2.0-rc2', artifacts: { mac: { key: 'private-dmg' } } },
    preview_credential_expires_at: '2026-12-20T13:00:00Z',
  };
  const setup = 'globalThis.fetch = async () => new Response(process.env.TEST_OPERATOR_STATE, {status: Number(process.env.TEST_OPERATOR_HTTP)})';
  const invoke = (body, status) => spawnSync(process.execPath, [
    '--import', 'data:text/javascript,' + encodeURIComponent(setup),
    fileURLToPath(new URL('./invoke-desktop-update-operator.mjs', import.meta.url)), '--output', output,
  ], { encoding: 'utf8', env: {
    ...process.env, TEST_OPERATOR_STATE: JSON.stringify(body), TEST_OPERATOR_HTTP: String(status),
    DESKTOP_UPDATE_OPERATOR_URL: 'https://operator.invalid/invoke', DESKTOP_UPDATE_INVOCATION_NONCE: 'test-nonce',
  } });
  const success = invoke(state, 200);
  assert.equal(success.status, 0, success.stderr);
  assert.deepEqual(JSON.parse(success.stdout), {
    ok: true, http_status: 200, revision: 42, mode: 'stable', stable_version: '1.1.0',
  });
  assert.deepEqual(JSON.parse(await readFile(output, 'utf8')), state);
  for (const error_code of ['desktop_update_revision_conflict', 'desktop_update_artifact_unready', 'private-error']) {
    const failure = invoke({ error_code, ...state }, 409);
    assert.equal(failure.status, 1, failure.stderr);
    assert.deepEqual(JSON.parse(failure.stdout), {
      ok: false, http_status: 409, ...(error_code === 'private-error' ? {} : { error_code }),
    });
  }
});

test('the runner reports transport, response, and Backbone failures without raw data', async t => {
  const dir = await mkdtemp(join(tmpdir(), 'desktop-operator-errors-'));
  t.after(() => rm(dir, { force: true, recursive: true }));
  const cases = [
    ["throw new TypeError('private-value', { cause: { code: 'ECONNRESET' } })",
      { stage: 'runner_to_operator_transport', error_code: 'ECONNRESET' }],
    ["return new Response('private-value', { status: 503 })",
      { stage: 'runner_to_operator_response', http_status: 503, error_code: 'operator_response_invalid' }],
    ["return new Response(null, { status: 302, headers: { Location: 'https://private-value.invalid/' } })",
      { stage: 'runner_to_operator_response', http_status: 302, error_code: 'operator_redirect' }],
    ["return Response.json({ error_code: 'operator_upstream_response_invalid', upstream_http_status: 502, detail: 'private-value' }, { status: 503 })",
      { http_status: 503, error_code: 'operator_upstream_response_invalid', upstream_http_status: 502 }],
    ["return Response.json({ error_code: 'operator_credential_store_unavailable', detail: 'private-value' }, { status: 503 })",
      { http_status: 503, error_code: 'operator_credential_store_unavailable' }],
  ];
  for (const [setup, expected] of cases) {
    const run = spawnSync(process.execPath, [
      '--import', 'data:text/javascript,' + encodeURIComponent('globalThis.fetch = async () => { ' + setup + ' }'),
      fileURLToPath(new URL('./invoke-desktop-update-operator.mjs', import.meta.url)),
      '--output', join(dir, 'receipt.json'),
    ], {
      encoding: 'utf8',
      env: { ...process.env, DESKTOP_UPDATE_OPERATOR_URL: 'https://operator.invalid/invoke',
        DESKTOP_UPDATE_INVOCATION_NONCE: 'private-value' },
    });
    assert.equal(run.status, 1);
    assert.doesNotMatch(run.stdout + run.stderr, /private-value/);
    assert.deepEqual(JSON.parse(run.stdout || run.stderr), { ok: false, ...expected });
  }
});

test('uses manual redirects supported by the deployed runtime and rejects redirects', async () => {
  let calls = 0;
  const fetcher = async (url, init) => {
    calls++;
    assert.equal(init.redirect, 'manual');
    return new Response(null, { status: 302, headers: { Location: 'https://elsewhere.invalid/' } });
  };
  const response = await handleOperatorRequest(request(), baseEnv, fetcher);
  assert.equal(response.status, 502);
  assert.equal((await response.json()).error_code, 'operator_upstream_redirect');
  assert.equal(calls, 1);
});

test('classifies failures without exposing credentials or upstream text', async () => {
  const failures = [
    [request(), { ...baseEnv, DESKTOP_UPDATE_OPERATOR_TOKENS_STORE: { get: async () => { throw new Error(token); } } }, fetch, 'operator_credential_store_unavailable', 503],
    [request(), baseEnv, async () => { throw new Error(token); }, 'operator_upstream_transport_failed', 503],
    [request(), baseEnv, async () => new Response(token, { status: 502 }), 'operator_upstream_response_invalid', 503],
    [request({ action: 'invalid' }), baseEnv, fetch, 'operator_request_invalid', 400],
  ];
  for (const [req, env, fetcher, code, status] of failures) {
    const response = await handleOperatorRequest(req, env, fetcher);
    assert.equal(response.status, status);
    const body = await response.text();
    assert.equal(JSON.parse(body).error_code, code);
    if (code === 'operator_upstream_response_invalid') assert.equal(JSON.parse(body).upstream_http_status, 502);
    assert.ok(!body.includes(token));
  }
});

test('fails closed for a bad nonce or mismatched receipt actor', async () => {
  assert.equal((await handleOperatorRequest(request(undefined, 'wrong'), baseEnv)).status, 401);
  const response = await handleOperatorRequest(request({
    action: 'recover', expected_revision: 14, operation_id: '00000000-0000-4000-8000-000000000000', reason: 'Release',
  }), baseEnv, async () => Response.json({ actor: 'someone-else' }));
  assert.equal(response.status, 502);
  assert.equal((await response.json()).error_code, 'operator_identity_mismatch');
});

test('forwards completion through the selected named operator', async () => {
  const operation = {
    action: 'complete',
    expected_revision: 17,
    operation_id: '00000000-0000-4000-8000-000000000000',
    reason: 'Accept the verified published candidate',
  };
  const fetcher = async (url, init) => {
    assert.equal(String(url), 'https://backbone-mem.nowledge.co/admin/desktop-updates');
    assert.equal(init.method, 'POST');
    assert.deepEqual(JSON.parse(init.body), operation);
    return Response.json({ ...operation, actor: 'hawkingrei', mode: 'completed' });
  };
  const response = await handleOperatorRequest(request(operation), baseEnv, fetcher);
  assert.equal(response.status, 200);
  assert.equal((await response.json()).mode, 'completed');
});

test('forwards an emergency stop through the selected named operator', async () => {
  const operation = {
    action: 'stop',
    expected_revision: 21,
    operation_id: '00000000-0000-4000-8000-000000000000',
    reason: 'Withdraw the current Desktop release',
  };
  const fetcher = async (url, init) => {
    assert.equal(String(url), 'https://backbone-mem.nowledge.co/admin/desktop-updates');
    assert.equal(init.method, 'POST');
    assert.deepEqual(JSON.parse(init.body), operation);
    return Response.json({ ...operation, actor: 'hawkingrei', mode: 'stopped' });
  };
  const response = await handleOperatorRequest(request(operation), baseEnv, fetcher);
  assert.equal(response.status, 200);
  assert.equal((await response.json()).mode, 'stopped');
});

function release(version) {
  const names = [
    `Nowledge.Mem_${version}_aarch64.dmg`,
    `Nowledge.Mem_${version}_x64.dmg`,
    `Nowledge.Mem_${version}_x64-setup.exe`,
    `Nowledge.Mem_${version}_amd64.AppImage`,
    `Nowledge.Mem_${version}_amd64.deb`,
    `Nowledge.Mem-${version}-1.x86_64.rpm`,
  ];
  return { assets: names.map((name) => ({ name, size: 123, digest: `sha256:${'b'.repeat(64)}` })) };
}

test('builds a six-platform manifest from matching Release and R2 identities', async () => {
  const manifest = await buildDesktopUpdateManifest({
    version: '0.10.101',
    sourceSha: 'c'.repeat(40),
    releaseNotes: 'https://mem.nowledge.co/changelog#0.10.101',
    pubDate: '2026-10-12T18:00:00Z',
    release: release('0.10.101'),
    headObject: async () => ({ ContentLength: 123, ETag: '"etag"' }),
  });
  assert.deepEqual(Object.keys(manifest.artifacts).sort(),
    ['linux-appimage', 'linux-deb', 'linux-rpm', 'mac', 'mac_intel', 'win']);
  assert.equal(manifest.artifacts.mac.etag, 'etag');
  assert.equal(manifest.artifacts['linux-rpm'].key,
    'app/0.10.101/x86_64-unknown-linux-gnu.rpm');
});

test('rejects a Release-to-R2 size mismatch', async () => {
  await assert.rejects(buildDesktopUpdateManifest({
    version: '0.10.101',
    sourceSha: 'c'.repeat(40),
    releaseNotes: '',
    pubDate: '2026-10-12T18:00:00Z',
    release: release('0.10.101'),
    headObject: async () => ({ ContentLength: 122, ETag: 'etag' }),
  }), /R2 size differs/);
});

test('a promoted candidate can be rebuilt from its approved receipt without reading the draft RC', async () => {
  const version = '0.10.101';
  const rc = '0.10.101-rc2';
  const args = {
    version, sourceSha: 'c'.repeat(40), releaseNotes: '',
    pubDate: '2026-10-12T18:00:00Z', release: release(version),
    headObject: async () => ({ ContentLength: 123, ETag: '"etag"' }),
    promotedFrom: rc,
  };
  const originalRelease = { ...release(rc), tagName: 'v' + rc, isPrerelease: true };
  const approved = await buildDesktopUpdateManifest({ ...args, originalRelease });
  assert.equal(approved.promoted_from, rc);
  assert.deepEqual(await buildDesktopUpdateManifest({ ...args, approvedManifest: approved }), approved);
  const different = structuredClone(approved);
  different.artifacts.mac.sha256 = 'd'.repeat(64);
  await assert.rejects(buildDesktopUpdateManifest({ ...args, approvedManifest: different }), /Approved GA artifact identity differs/);
  originalRelease.assets[0].digest = 'sha256:' + 'd'.repeat(64);
  await assert.rejects(buildDesktopUpdateManifest({ ...args, originalRelease }), /Original RC artifact identity differs/);
});
