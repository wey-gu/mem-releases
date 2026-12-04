// Guarded operator cleanup for an incomplete public R2 version.
//
// The SOP keeps normal promotion fail-closed when any app/<version>/ object
// already exists. A direct-GA failure can therefore leave a version that can
// never be promoted again. This helper removes exactly the six shipped keys
// after an operator confirms the version never reached a published Release.
import { pathToFileURL } from 'node:url';

export const VERSION_FILES = [
  'aarch64-apple-darwin.dmg',
  'x86_64-apple-darwin.dmg',
  'x86_64-pc-windows-msvc.exe',
  'x86_64-unknown-linux-gnu.deb',
  'x86_64-unknown-linux-gnu.AppImage',
  'x86_64-unknown-linux-gnu.rpm',
];

export async function deleteR2Version({ version, confirmation, head, remove, log = () => {} }) {
  if (!/^\d+\.\d+\.\d+$/.test(version || '')) {
    throw new Error('Version must be clean semver');
  }
  if (confirmation !== `delete app/${version}`) {
    throw new Error(`Confirmation must be exactly: delete app/${version}`);
  }
  const deleted = [];
  for (const file of VERSION_FILES) {
    const key = `app/${version}/${file}`;
    try {
      await head(key);
    } catch (error) {
      if (error?.$metadata?.httpStatusCode === 404) continue;
      throw new Error(`${key}: R2 status unknown; refusing cleanup`, { cause: error });
    }
    await remove(key);
    log(`deleted ${key}`);
    deleted.push(key);
  }
  return deleted;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const [version, confirmation] = process.argv.slice(2);
  try {
    const { S3Client, HeadObjectCommand, DeleteObjectCommand } = await import('@aws-sdk/client-s3');
    const bucket = process.env.R2_BUCKET_NAME;
    if (!bucket || !process.env.CLOUDFLARE_ACCOUNT_ID || !process.env.R2_ACCESS_KEY_ID
      || !process.env.R2_SECRET_ACCESS_KEY) {
      throw new Error('R2 credentials and bucket are required');
    }
    const client = new S3Client({
      region: 'auto',
      endpoint: `https://${process.env.CLOUDFLARE_ACCOUNT_ID}.r2.cloudflarestorage.com`,
      credentials: {
        accessKeyId: process.env.R2_ACCESS_KEY_ID,
        secretAccessKey: process.env.R2_SECRET_ACCESS_KEY,
      },
    });
    const deleted = await deleteR2Version({
      version,
      confirmation,
      head: (key) => client.send(new HeadObjectCommand({ Bucket: bucket, Key: key })),
      remove: (key) => client.send(new DeleteObjectCommand({ Bucket: bucket, Key: key })),
      log: (line) => console.log(line),
    });
    console.log(`Removed ${deleted.length} object(s) for ${version}`);
  } catch (error) {
    console.error(error);
    process.exitCode = 1;
  }
}
