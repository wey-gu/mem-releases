import test from 'node:test';
import assert from 'node:assert/strict';
import { deleteR2Version, VERSION_FILES } from './delete-r2-version.mjs';

const missing = () => Promise.reject({ $metadata: { httpStatusCode: 404 } });

test('deletes every shipped key that exists', async () => {
  const removed = [];
  const deleted = await deleteR2Version({
    version: '0.10.129',
    confirmation: 'delete app/0.10.129',
    head: () => Promise.resolve({}),
    remove: (key) => { removed.push(key); return Promise.resolve(); },
  });
  assert.deepEqual(removed, VERSION_FILES.map((file) => `app/0.10.129/${file}`));
  assert.equal(deleted.length, VERSION_FILES.length);
});

test('missing keys are skipped without failing', async () => {
  const removed = [];
  const deleted = await deleteR2Version({
    version: '0.10.129',
    confirmation: 'delete app/0.10.129',
    head: missing,
    remove: (key) => { removed.push(key); return Promise.resolve(); },
  });
  assert.deepEqual(removed, []);
  assert.deepEqual(deleted, []);
});

test('unknown R2 status fails closed', async () => {
  await assert.rejects(deleteR2Version({
    version: '0.10.129',
    confirmation: 'delete app/0.10.129',
    head: () => Promise.reject({ $metadata: { httpStatusCode: 403 } }),
    remove: () => Promise.resolve(),
  }), /status unknown/);
});

test('rejects a mismatched confirmation', async () => {
  await assert.rejects(deleteR2Version({
    version: '0.10.129',
    confirmation: 'delete',
    head: missing,
    remove: () => Promise.resolve(),
  }), /Confirmation must be exactly/);
});
