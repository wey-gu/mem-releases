#!/usr/bin/env node
import { createHash } from 'node:crypto';
import { createReadStream } from 'node:fs';
import { readFile, stat, writeFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { GetObjectCommand, PutObjectCommand, S3Client } from '@aws-sdk/client-s3';

const PLATFORMS = {
  mac: 'aarch64-apple-darwin',
  mac_intel: 'x86_64-apple-darwin',
};

function requireThat(condition, message) {
  if (!condition) throw new Error(message);
}

async function digest(stream) {
  const hash = createHash('sha256');
  let size = 0;
  for await (const chunk of stream) {
    hash.update(chunk);
    size += chunk.length;
  }
  return { size, sha256: hash.digest('hex') };
}

export async function prepareDesktopPreview(plan, store) {
  const { version, source_sha, release_notes, pub_date, build_run_id, build_workflow_sha, build_attempt, platforms } = plan;
  requireThat(/^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)-rc[1-9]\d*$/.test(version), 'Expected a full RC version');
  requireThat(typeof source_sha === 'string' && /^[a-f0-9]{40}$/.test(source_sha), 'Expected a full Mem source SHA');
  requireThat(typeof build_run_id === 'string' && /^[1-9]\d*$/.test(build_run_id), 'Expected the exact build run ID');
  requireThat(typeof build_workflow_sha === 'string' && /^[a-f0-9]{40}$/.test(build_workflow_sha)
    && typeof build_attempt === 'string' && /^[1-9]\d*$/.test(build_attempt), 'Expected the exact build workflow SHA and attempt');
  requireThat(typeof release_notes === 'string' && release_notes.length <= 8000 && Number.isFinite(Date.parse(pub_date)), 'Invalid release notes or timestamp');
  requireThat(platforms && Object.keys(platforms).sort().join() === Object.keys(PLATFORMS).sort().join(), 'Both macOS platforms are required');
  const checked = [];
  for (const [platform, target] of Object.entries(PLATFORMS)) {
    const { package: file, receipt: proof, artifact_id } = platforms[platform];
    requireThat(typeof artifact_id === 'string' && /^[1-9]\d*$/.test(artifact_id), 'Expected an immutable macOS artifact ID');
    const receipt = JSON.parse(await readFile(proof, 'utf8'));
    requireThat(receipt.schema === 1 && receipt.passed === true && receipt.platform === platform
      && receipt.release_tag === 'v' + version && receipt.source_sha === source_sha
      && receipt.build_run_id === build_run_id && receipt.build_workflow_sha === build_workflow_sha
      && receipt.build_attempt === build_attempt && receipt.artifact_id === artifact_id
      && receipt.build_release_output === 'Nowledge Mem ' + version + ' (' + platform + ')',
    'Packaged Desktop receipt does not qualify ' + platform);
    const local = await stat(file);
    requireThat(local.isFile() && local.size > 0 && local.size <= 4_000_000_000, 'Invalid macOS package size');
    const identity = await digest(createReadStream(file));
    requireThat(identity.size === local.size && identity.sha256 === receipt.package_sha256, 'Package does not match its receipt for ' + platform);
    checked.push({ platform, key: 'app/' + version + '/' + target + '.dmg', file, ...identity });
  }

  const artifacts = {};
  for (const { platform, key, file, size, sha256 } of checked) {
    await store.putIfAbsent(key, file, size);
    const { etag, body } = await store.read(key);
    const remote = await digest(body);
    requireThat(typeof etag === 'string' && etag.length > 0, 'Missing R2 object ETag for ' + platform);
    requireThat(remote.size === size && remote.sha256 === sha256, 'Existing R2 object does not match the RC for ' + platform);
    artifacts[platform] = { key, size, sha256, etag };
  }
  return { version, source_sha, release_notes, pub_date, artifacts };
}

function privateR2(env) {
  const accountId = env.CLOUDFLARE_ACCOUNT_ID;
  const bucket = env.DESKTOP_PREVIEW_R2_BUCKET;
  requireThat(/^[a-f0-9]{32}$/.test(accountId ?? '') && bucket && env.R2_BUCKET_NAME && bucket !== env.R2_BUCKET_NAME,
    'A dedicated Desktop Preview R2 bucket and account ID are required');
  requireThat(env.DESKTOP_PREVIEW_R2_ACCESS_KEY_ID && env.DESKTOP_PREVIEW_R2_SECRET_ACCESS_KEY,
    'Private R2 credentials are required');
  const client = new S3Client({
    region: 'auto',
    endpoint: 'https://' + accountId + '.r2.cloudflarestorage.com',
    credentials: { accessKeyId: env.DESKTOP_PREVIEW_R2_ACCESS_KEY_ID, secretAccessKey: env.DESKTOP_PREVIEW_R2_SECRET_ACCESS_KEY },
    requestChecksumCalculation: 'WHEN_REQUIRED',
    maxAttempts: 1,
  });
  return {
    async putIfAbsent(key, file, size) {
      const stream = createReadStream(file);
      try {
        await client.send(new PutObjectCommand({
          Bucket: bucket, Key: key, Body: stream, ContentLength: size,
          IfNoneMatch: '*', CacheControl: 'no-store', ContentType: 'application/octet-stream',
        }));
      } catch (error) {
        if (error?.$metadata?.httpStatusCode !== 412) throw error;
      } finally {
        stream.destroy();
      }
    },
    async read(key) {
      const object = await client.send(new GetObjectCommand({ Bucket: bucket, Key: key }));
      return { etag: object.ETag?.replace(/^"|"$/g, ''), body: object.Body };
    },
  };
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    const { values: { input, output } } = parseArgs({
      options: { input: { type: 'string' }, output: { type: 'string' } },
    });
    requireThat(input && output, 'Specify --input and --output');
    const plan = JSON.parse(await readFile(input, 'utf8'));
    const manifest = await prepareDesktopPreview(plan, privateR2(process.env));
    await writeFile(output, JSON.stringify(manifest, null, 2) + '\n', { mode: 0o600 });
  } catch (error) {
    console.error(error?.$metadata ? 'Desktop Preview R2 operation failed' : error.message);
    process.exitCode = 1;
  }
}
