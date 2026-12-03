import test from 'node:test';
import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, readFile, rm, writeFile } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { prepareDesktopPreview } from './prepare-desktop-preview.mjs';

async function fixture(t) {
  const temp = await mkdtemp(join(tmpdir(), 'desktop-preview-test-'));
  t.after(() => rm(temp, { force: true, recursive: true }));
  const plan = {
    release_notes: 'Preview',
    version: '1.1.0-rc2',
    source_sha: 'f'.repeat(40),
    pub_date: '2026-12-02T00:00:00Z',
    build_run_id: '12345',
    build_attempt: '2',
    build_workflow_sha: 'e'.repeat(40),
    platforms: {},
  };
  for (const platform of ['mac', 'mac_intel']) {
    const file = join(temp, platform + '.dmg');
    const receipt = join(temp, platform + '.json');
    const artifact_id = platform === 'mac' ? '101' : '102';
    const bytes = Buffer.from('test package ' + platform);
    await writeFile(file, bytes);
    await writeFile(receipt, JSON.stringify({
      schema: 1, passed: true, platform,
      release_tag: 'v' + plan.version, source_sha: plan.source_sha, build_run_id: plan.build_run_id,
      build_attempt: plan.build_attempt, build_workflow_sha: plan.build_workflow_sha, artifact_id,
      build_release_output: 'Nowledge Mem ' + plan.version + ' (' + platform + ')',
      package_sha256: createHash('sha256').update(bytes).digest('hex'),
    }));
    plan.platforms[platform] = { package: file, receipt, artifact_id };
  }
  const objects = new Map();
  return {
    plan, objects,
    store: {
      async putIfAbsent(key, file) {
        if (!objects.has(key)) objects.set(key, await readFile(file));
      },
      async read(key) {
        return { etag: key, body: [objects.get(key)] };
      },
    },
  };
}

test('registers only qualified macOS artifacts read back from R2 and does not replace existing bytes', async t => {
  const { plan, objects, store } = await fixture(t);
  const result = await prepareDesktopPreview(plan, store);
  assert.deepEqual(Object.keys(result.artifacts), ['mac', 'mac_intel']);
  const key = result.artifacts.mac.key;
  assert.equal(key, 'app/1.1.0-rc2/aarch64-apple-darwin.dmg');
  assert.equal(result.artifacts.mac.sha256, createHash('sha256').update(objects.get(key)).digest('hex'));
  assert.deepEqual(await prepareDesktopPreview(plan, store), result);
  objects.set(key, Buffer.from('existing different bytes'));
  await assert.rejects(prepareDesktopPreview(plan, store), /Existing R2 object does not match/);
  assert.equal(objects.get(key).toString(), 'existing different bytes');
});

test('wrong or missing installed RC evidence refuses publication before any upload', async t => {
  const { plan, objects, store } = await fixture(t);
  const path = plan.platforms.mac_intel.receipt;
  const receipt = JSON.parse(await readFile(path, 'utf8'));
  for (const build_release_output of [null, 'Nowledge Mem 1.1.0-rc1 (mac_intel)']) {
    await writeFile(path, JSON.stringify({ ...receipt, build_release_output }));
    await assert.rejects(prepareDesktopPreview(plan, store), /receipt does not qualify mac_intel/);
    assert.equal(objects.size, 0);
  }
});

test('a receipt from another build attempt, workflow commit or artifact cannot publish', async t => {
  const { plan, objects, store } = await fixture(t);
  const path = plan.platforms.mac_intel.receipt;
  const receipt = JSON.parse(await readFile(path, 'utf8'));
  for (const override of [{ build_attempt: '1' }, { build_workflow_sha: '0'.repeat(40) }, { artifact_id: '101' }]) {
    await writeFile(path, JSON.stringify({ ...receipt, ...override }));
    await assert.rejects(prepareDesktopPreview(plan, store), /receipt does not qualify mac_intel/);
    assert.equal(objects.size, 0);
  }
});
