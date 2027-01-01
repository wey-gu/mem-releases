import { appendFileSync } from 'node:fs';
import { pathToFileURL } from 'node:url';

// The Bazel server requires a native host. Only arm64 can use the M4 pool.
// Keep the original label for workflows pinned to older release tags.
const MINI_NAMES = new Set(['mac-mini-m4', 'mac-mini-jp']);
export const SELF_HOSTED = ['self-hosted', 'macOS', 'mac-mini-m4'];
export const HOSTED = { arm64: ['macos-15'], x86_64: ['macos-15-intel'] };

function labels(selfHosted) {
  return selfHosted
    ? { arm64: SELF_HOSTED, x86_64: HOSTED.x86_64, selfHosted: true }
    : { ...HOSTED, selfHosted: false };
}

export function selectRunner(mode, runners = []) {
  if (mode === 'hosted') return labels(false);
  if (mode === 'self-hosted') return labels(true);
  if (mode !== 'auto') throw new Error('Invalid macOS runner selection');
  // GitHub assigns the arm64 leg to any idle matching runner. If both are busy,
  // queue as before. A validation-only machine must not count as available.
  return labels(runners.some(r => MINI_NAMES.has(r.name) && r.status === 'online' &&
    SELF_HOSTED.every(required => r.labels?.some(l => l.name === required))));
}

export async function resolveRunner(mode, token, repository, fetcher = fetch) {
  if (mode !== 'auto') return selectRunner(mode);
  if (!token) return labels(false);
  try {
    const response = await fetcher(`https://api.github.com/repos/${repository}/actions/runners?per_page=100`, {
      headers: { Authorization: `Bearer ${token}`, Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28' },
      signal: AbortSignal.timeout(10000),
    });
    if (!response.ok) return labels(false);
    const inventory = await response.json();
    return selectRunner(mode, Array.isArray(inventory.runners) ? inventory.runners : []);
  } catch {
    // Availability/auth/network failure must never block the hosted build.
    return labels(false);
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const mode = process.env.MACOS_RUNNER_MODE || 'auto';
  const picked = await resolveRunner(mode, process.env.RUNNER_INVENTORY_TOKEN,
    process.env.GITHUB_REPOSITORY, fetch);
  appendFileSync(process.env.GITHUB_OUTPUT,
    `arm64=${JSON.stringify(picked.arm64)}\nx86_64=${JSON.stringify(picked.x86_64)}\nself_hosted=${picked.selfHosted}\n`);
  appendFileSync(process.env.GITHUB_STEP_SUMMARY,
    `### macOS runner selection\nMode \`${mode}\`: arm64 \`${picked.arm64.join(',')}\`, x86_64 \`${picked.x86_64.join(',')}\`\n`);
  console.log(`Selected macOS runners (${mode}): arm64=${picked.arm64} x86_64=${picked.x86_64}`);
}
