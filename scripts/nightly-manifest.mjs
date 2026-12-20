import { createHash, createPrivateKey, createPublicKey, randomUUID, sign, verify } from 'node:crypto';
import { readFile } from 'node:fs/promises';
import { pathToFileURL } from 'node:url';
import { desktopPlatforms } from './verify-controlled-desktop-update.mjs';

const sha256 = bytes => createHash('sha256').update(bytes).digest('hex');
const positive = value => Number.isSafeInteger(value) && value > 0;

function requireValid(ok, field) {
  if (!ok) throw new Error(`Invalid Nightly ${field}`);
}

function decode(text, size) {
  const bytes = Buffer.from(text, 'base64');
  requireValid(bytes.length === size && bytes.toString('base64') === text, 'base64');
  return bytes;
}

// The approval digest comes from the independent qualification job, never the build.
export function approvedManifest(input, settings) {
  const { NMEM_NIGHTLY_KEY: key, NMEM_NIGHTLY_ENVIRONMENT: environment,
    NMEM_NIGHTLY_ORIGIN: origin, NMEM_APPROVED_MANIFEST_SHA256: digest } = settings;
  const raw = decode(key, 32);
  const text = input.replace(/\r?\n$/, '');
  requireValid(sha256(text) === digest, 'approval digest');
  const m = JSON.parse(text);
  requireValid(JSON.stringify(m) === text && m?.channel === 'nightly', 'qualified JSON');
  requireValid(['production', 'staging'].includes(environment) && m.environment === environment,
    'environment');
  const url = new URL(origin);
  requireValid(url.protocol === 'https:' && url.origin === origin && m.origin === origin, 'origin');
  requireValid(m.keySha256 === sha256(raw), 'trust root');
  requireValid([m.source, m.tools].every(s => typeof s === 'string' && /^[a-f0-9]{40}$/.test(s))
    && typeof m.run === 'string' && /^[1-9]\d{0,18}$/.test(m.run)
    && [m.attempt, m.built, m.generation].every(positive), 'provenance');
  requireValid(typeof m.base === 'string' && /^(0|[1-9]\d{0,8})(\.(0|[1-9]\d{0,8})){2}$/.test(m.base)
    && typeof m.allocated === 'string' && /^\d{8}$/.test(m.allocated)
    && m.version === `${m.base}-nightly.${m.allocated}.${m.generation}`, 'version');
  requireValid(Object.keys(m.artifacts ?? {}).length === desktopPlatforms.length, 'platform count');
  for (const platform of desktopPlatforms) {
    const artifact = m.artifacts[platform];
    requireValid(positive(artifact?.size) && typeof artifact.sha256 === 'string'
      && /^[a-f0-9]{64}$/.test(artifact.sha256), platform);
  }
  const publicKey = createPublicKey({
    format: 'jwk', key: { kty: 'OKP', crv: 'Ed25519', x: raw.toString('base64url') },
  });
  return { text, publicKey, origin };
}

export function verifyManifest({ text, publicKey }, signature) {
  requireValid(verify(null, Buffer.from(text), publicKey, decode(signature, 64)), 'signature');
}

export function signManifest(approved, pem) {
  const key = createPrivateKey(pem);
  requireValid(key.asymmetricKeyType === 'ed25519' && createPublicKey(key).equals(approved.publicKey),
    'signing key');
  const signature = sign(null, Buffer.from(approved.text), key).toString('base64');
  verifyManifest(approved, signature);
  return signature;
}

// Nightly has one signed envelope covering all six platforms.
export async function readback(approved, fetcher = fetch) {
  const requestId = randomUUID();
  const response = await fetcher(`${approved.origin}/latest?request_id=${requestId}`, {
    redirect: 'error', signal: AbortSignal.timeout(30000),
    headers: { 'Cache-Control': 'no-cache', 'x-nmem-installed-channel': 'nightly' },
  });
  requireValid(response.status === 200 && response.headers.get('Cache-Control')?.split(',')
    .some(token => token.trim().toLowerCase() === 'no-store'), 'latest response');
  const chunks = [];
  let size = 0;
  for await (const chunk of response.body) {
    size += chunk.length;
    requireValid(size <= 32768, 'envelope size');
    chunks.push(chunk);
  }
  const body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
  requireValid(body.request_id === requestId && body.manifest === approved.text, 'latest identity');
  verifyManifest(approved, body.signature);
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [, , action, path, proof] = process.argv;
  try {
    const approved = approvedManifest(await readFile(path, 'utf8'), process.env);
    if (action === 'sign') {
      const key = await readFile(process.env.NMEM_NIGHTLY_SIGNING_KEY_FILE);
      console.log(signManifest(approved, key));
    } else if (action === 'verify') {
      verifyManifest(approved, (await readFile(proof, 'utf8')).trim());
    } else if (action === 'readback') {
      await readback(approved);
    } else throw new Error('Expected sign, verify or readback');
  } catch (error) {
    console.error(error.message.startsWith('Invalid Nightly ') ? error.message : 'Nightly manifest operation failed');
    process.exitCode = 1;
  }
}
