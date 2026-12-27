// Release-tools helpers for the isolated Desktop Nightly workflow.
// Handles non-secret build env export, receipt assembly, R2 inbox upload,
// and six-platform download verification without touching Stable/RC surfaces.
import { createHash } from 'node:crypto';
import { createReadStream, readdirSync, statSync } from 'node:fs';
import { readFile, writeFile } from 'node:fs/promises';
import { basename, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';
import { approvedManifest } from './nightly-manifest.mjs';
import { desktopPlatforms } from './verify-controlled-desktop-update.mjs';

export const REQUIRED_BUILD_ENV_KEYS = [
  'NMEM_RELEASE_SOURCE',
  'NMEM_PRODUCER_EPOCH',
  'NMEM_RELEASE_CHANNEL',
  'NMEM_NIGHTLY_ENVIRONMENT',
  'NMEM_NIGHTLY_ORIGIN',
  'NMEM_NIGHTLY_KEY',
  'NMEM_NIGHTLY_VERSION',
];

const PLATFORM_EXTENSIONS = {
  mac: '.dmg',
  mac_intel: '.dmg',
  win: '.exe',
  'linux-appimage': '.AppImage',
  'linux-deb': '.deb',
  'linux-rpm': '.rpm',
};

function requireValid(ok, message) {
  if (!ok) throw new Error(`Invalid Nightly release state: ${message}`);
}

export async function sha256Stream(stream) {
  const hash = createHash('sha256');
  let size = 0;
  for await (const chunk of stream) {
    hash.update(chunk);
    size += chunk.length;
  }
  return { sha256: hash.digest('hex'), size };
}

export async function sha256File(filePath) {
  const stat = statSync(filePath);
  requireValid(stat.isFile() && stat.size > 0, `expected non-empty file at ${filePath}`);
  const result = await sha256Stream(createReadStream(filePath));
  requireValid(result.size === stat.size, `size changed while hashing ${filePath}`);
  return result;
}

export function singleLineValue(value, name) {
  const text = String(value ?? '');
  requireValid(text.length > 0 && !/[\r\n]/.test(text), `${name} must be a non-empty single line`);
  return text;
}

export function buildPrepareInput({ source, tools, base, run, attempt }) {
  requireValid(/^[0-9a-f]{40}$/.test(source || ''), 'source must be a 40-hex commit SHA');
  requireValid(/^[0-9a-f]{40}$/.test(tools || ''), 'tools must be a 40-hex commit SHA');
  requireValid(/^(0|[1-9]\d{0,8})(\.(0|[1-9]\d{0,8})){2}$/.test(base || ''), 'base must be X.Y.Z');
  requireValid(/^[1-9]\d{0,18}$/.test(String(run || '')), 'run must be a positive decimal string');
  const attemptNum = Number(attempt);
  requireValid(Number.isSafeInteger(attemptNum) && attemptNum > 0, 'attempt must be a positive integer');
  return { source, tools, base, run: String(run), channel: 'nightly', attempt: attemptNum };
}

export function formatGithubOutputs(candidate, envMap) {
  const keys = Object.keys(envMap ?? {}).sort();
  requireValid(
    JSON.stringify(keys) === JSON.stringify([...REQUIRED_BUILD_ENV_KEYS].sort()),
    `unexpected build env keys: ${keys.join(',')}`,
  );
  requireValid(envMap.NMEM_RELEASE_CHANNEL === 'nightly', 'channel must be nightly');
  requireValid(Number.isSafeInteger(candidate?.generation) && candidate.generation > 0, 'generation');
  requireValid(/^\d{8}$/.test(candidate?.allocated || ''), 'allocated');
  const lines = [
    `nmem_release_source=${singleLineValue(envMap.NMEM_RELEASE_SOURCE, 'NMEM_RELEASE_SOURCE')}`,
    `nmem_producer_epoch=${singleLineValue(envMap.NMEM_PRODUCER_EPOCH, 'NMEM_PRODUCER_EPOCH')}`,
    `nmem_release_channel=${singleLineValue(envMap.NMEM_RELEASE_CHANNEL, 'NMEM_RELEASE_CHANNEL')}`,
    `nmem_nightly_environment=${singleLineValue(envMap.NMEM_NIGHTLY_ENVIRONMENT, 'NMEM_NIGHTLY_ENVIRONMENT')}`,
    `nmem_nightly_origin=${singleLineValue(envMap.NMEM_NIGHTLY_ORIGIN, 'NMEM_NIGHTLY_ORIGIN')}`,
    `nmem_nightly_key=${singleLineValue(envMap.NMEM_NIGHTLY_KEY, 'NMEM_NIGHTLY_KEY')}`,
    `nmem_nightly_version=${singleLineValue(envMap.NMEM_NIGHTLY_VERSION, 'NMEM_NIGHTLY_VERSION')}`,
    `generation=${singleLineValue(candidate.generation, 'generation')}`,
    `allocated=${singleLineValue(candidate.allocated, 'allocated')}`,
    `base=${singleLineValue(candidate.base, 'base')}`,
  ];
  return `${lines.join('\n')}\n`;
}

export function findPlatformPackage(packagesDir, platform) {
  const ext = PLATFORM_EXTENSIONS[platform];
  requireValid(Boolean(ext), `unknown platform ${platform}`);
  const dir = join(packagesDir, platform);
  const matches = readdirSync(dir)
    .filter((entry) => entry.endsWith(ext))
    .map((entry) => resolve(dir, entry))
    .filter((filePath) => statSync(filePath).isFile());
  requireValid(matches.length === 1, `expected exactly one ${ext} for ${platform} in ${dir}, found ${matches.length}`);
  return matches[0];
}

export async function assembleReceipts({ candidate, receiptsDir, packagesDir }) {
  const assembled = {};
  for (const platform of desktopPlatforms) {
    const receiptPath = join(receiptsDir, `receipt-${platform}.json`);
    const receipt = JSON.parse(await readFile(receiptPath, 'utf8'));
    requireValid(receipt?.platform === platform, `receipt platform mismatch for ${platform}`);
    const pkgPath = findPlatformPackage(packagesDir, platform);
    const actual = await sha256File(pkgPath);
    requireValid(actual.size === receipt.size, `${platform}: package size does not match receipt`);
    requireValid(actual.sha256 === receipt.sha256, `${platform}: package SHA-256 does not match receipt`);
    requireValid(receipt.source === candidate.source && receipt.version === candidate.version,
      `${platform}: receipt identity does not match candidate`);
    assembled[platform] = { ...receipt, path: pkgPath };
  }
  return assembled;
}

export function manifestDigest(manifestText) {
  const compact = manifestText.replace(/\r?\n$/, '');
  const parsed = JSON.parse(compact);
  requireValid(JSON.stringify(parsed) === compact, 'manifest must be compact JSON');
  return createHash('sha256').update(compact).digest('hex');
}

export function inboxKey(generation, platform, sha256) {
  requireValid(Number.isSafeInteger(generation) && generation > 0, 'generation');
  requireValid(desktopPlatforms.includes(platform), `platform ${platform}`);
  requireValid(/^[a-f0-9]{64}$/.test(sha256 || ''), 'sha256');
  return `nightly/${generation}/${platform}/${sha256}`;
}

export async function uploadInbox({ manifestText, settings, packagesDir, head, get, put }) {
  const approved = approvedManifest(manifestText, settings);
  const manifest = JSON.parse(approved.text);
  const uploaded = {};
  for (const platform of desktopPlatforms) {
    const artifact = manifest.artifacts[platform];
    const pkgPath = findPlatformPackage(packagesDir, platform);
    const actual = await sha256File(pkgPath);
    requireValid(actual.size === artifact.size, `${platform}: local size mismatch`);
    requireValid(actual.sha256 === artifact.sha256, `${platform}: local SHA-256 mismatch`);
    const key = inboxKey(manifest.generation, platform, artifact.sha256);
    let exists = false;
    try {
      await head(key);
      exists = true;
    } catch (error) {
      if (error?.$metadata?.httpStatusCode !== 404) {
        throw new Error(`${key}: inbox status unknown`, { cause: error });
      }
    }
    if (exists) {
      const remote = await sha256Stream(await get(key));
      requireValid(remote.size === artifact.size && remote.sha256 === artifact.sha256,
        `${key}: existing inbox object differs from qualified artifact`);
      uploaded[platform] = { key, action: 'reused' };
      continue;
    }
    await put(key, pkgPath, {
      generation: String(manifest.generation),
      platform,
      sha256: artifact.sha256,
      version: manifest.version,
      filename: basename(pkgPath),
      size: artifact.size,
    });
    const delivered = await sha256Stream(await get(key));
    requireValid(delivered.size === artifact.size && delivered.sha256 === artifact.sha256,
      `${key}: uploaded inbox object verification failed`);
    uploaded[platform] = { key, action: 'uploaded' };
  }
  return uploaded;
}

export async function verifyDownloads({ manifestText, settings, fetcher = fetch }) {
  const approved = approvedManifest(manifestText, settings);
  const manifest = JSON.parse(approved.text);
  const results = {};
  for (const platform of desktopPlatforms) {
    const artifact = manifest.artifacts[platform];
    const key = inboxKey(manifest.generation, platform, artifact.sha256);
    const url = `${approved.origin}/${key}`;
    const response = await fetcher(url, {
      redirect: 'error',
      signal: AbortSignal.timeout(180000),
      headers: { 'x-nmem-installed-channel': 'nightly' },
    });
    requireValid(response.status === 200 && response.body != null,
      `${platform}: unexpected download response (${response.status})`);
    const observed = await sha256Stream(response.body);
    requireValid(observed.size === artifact.size,
      `${platform}: downloaded size ${observed.size} != ${artifact.size}`);
    requireValid(observed.sha256 === artifact.sha256,
      `${platform}: downloaded SHA-256 ${observed.sha256} != ${artifact.sha256}`);
    results[platform] = { url, size: observed.size, sha256: observed.sha256 };
  }
  return results;
}

async function runCli(argv) {
  const [action, ...rest] = argv;
  if (action === 'prepare-input') {
    const [outPath] = rest;
    requireValid(Boolean(outPath), 'prepare-input requires <out.json>');
    const payload = buildPrepareInput({
      source: process.env.NIGHTLY_SOURCE_SHA,
      tools: process.env.NIGHTLY_TOOLS_SHA,
      base: process.env.NIGHTLY_BASE_VERSION,
      run: process.env.NIGHTLY_RUN_ID,
      attempt: process.env.NIGHTLY_RUN_ATTEMPT,
    });
    await writeFile(outPath, `${JSON.stringify(payload)}\n`, 'utf8');
    return;
  }
  if (action === 'export-env') {
    const [candidatePath, envPath, githubOutput] = rest;
    requireValid(Boolean(candidatePath && envPath && githubOutput),
      'export-env requires <candidate.json> <env.json> <github-output>');
    const candidate = JSON.parse(await readFile(candidatePath, 'utf8'));
    const envMap = JSON.parse(await readFile(envPath, 'utf8'));
    await writeFile(githubOutput, formatGithubOutputs(candidate, envMap), { flag: 'a', encoding: 'utf8' });
    return;
  }
  if (action === 'assemble-receipts') {
    const [candidatePath, receiptsDir, packagesDir, outPath] = rest;
    requireValid(Boolean(candidatePath && receiptsDir && packagesDir && outPath),
      'assemble-receipts requires <candidate.json> <receipts-dir> <packages-dir> <out.json>');
    const candidate = JSON.parse(await readFile(candidatePath, 'utf8'));
    const assembled = await assembleReceipts({ candidate, receiptsDir, packagesDir });
    await writeFile(outPath, `${JSON.stringify(assembled)}\n`, 'utf8');
    return;
  }
  if (action === 'digest') {
    const [manifestPath] = rest;
    requireValid(Boolean(manifestPath), 'digest requires <manifest.json>');
    console.log(manifestDigest(await readFile(manifestPath, 'utf8')));
    return;
  }
  if (action === 'upload-inbox') {
    const [manifestPath, packagesDir] = rest;
    requireValid(Boolean(manifestPath && packagesDir),
      'upload-inbox requires <manifest.json> <packages-dir>');
    const bucket = process.env.NIGHTLY_INBOX_R2_BUCKET;
    requireValid(
      Boolean(bucket && process.env.CLOUDFLARE_ACCOUNT_ID
        && process.env.NIGHTLY_INBOX_R2_ACCESS_KEY_ID
        && process.env.NIGHTLY_INBOX_R2_SECRET_ACCESS_KEY),
      'Nightly R2 inbox credentials and bucket are required',
    );
    const { S3Client, HeadObjectCommand, GetObjectCommand, PutObjectCommand } =
      await import('@aws-sdk/client-s3');
    const client = new S3Client({
      region: 'auto',
      endpoint: `https://${process.env.CLOUDFLARE_ACCOUNT_ID}.r2.cloudflarestorage.com`,
      credentials: {
        accessKeyId: process.env.NIGHTLY_INBOX_R2_ACCESS_KEY_ID,
        secretAccessKey: process.env.NIGHTLY_INBOX_R2_SECRET_ACCESS_KEY,
      },
    });
    const manifestText = await readFile(manifestPath, 'utf8');
    const uploaded = await uploadInbox({
      manifestText,
      settings: process.env,
      packagesDir,
      head: (Key) => client.send(new HeadObjectCommand({ Bucket: bucket, Key })),
      get: async (Key) => (await client.send(new GetObjectCommand({ Bucket: bucket, Key }))).Body,
      put: (Key, filePath, meta) => client.send(new PutObjectCommand({
        Bucket: bucket,
        Key,
        Body: createReadStream(filePath),
        ContentLength: meta.size,
        ContentType: 'application/octet-stream',
        ContentDisposition: `attachment; filename="${meta.filename.replace(/["\\]/g, '_')}"`,
        Metadata: {
          generation: meta.generation,
          platform: meta.platform,
          sha256: meta.sha256,
          version: meta.version,
        },
      })),
    });
    console.log(JSON.stringify(uploaded));
    return;
  }
  if (action === 'verify-downloads') {
    const [manifestPath] = rest;
    requireValid(Boolean(manifestPath), 'verify-downloads requires <manifest.json>');
    const manifestText = await readFile(manifestPath, 'utf8');
    const results = await verifyDownloads({ manifestText, settings: process.env });
    console.log(JSON.stringify(results));
    return;
  }
  throw new Error('Expected prepare-input, export-env, assemble-receipts, digest, upload-inbox, or verify-downloads');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  try {
    await runCli(process.argv.slice(2));
  } catch (error) {
    console.error(error?.message || 'Nightly release operation failed');
    process.exitCode = 1;
  }
}
