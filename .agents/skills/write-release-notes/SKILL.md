---
name: write-release-notes
description: >-
  Draft, audit, validate, and finalize Nowledge Mem release notes and public
  changelogs from a fixed release commit range. Use when asked to write release
  notes, draft or review a changelog entry, update changelog.ts and
  changelog-ja.json, generate a GitHub GA release body or Slack GA announcement,
  audit commits for user-facing changes, or date a GA changelog after
  publication. Do not use for cutting tags, running build workflows, or editing
  general product documentation pages.
metadata:
  title: Write Release Notes
  icon: 📝
---

# Write Release Notes

Produce accurate, benefit-led, action-oriented release notes and changelogs for
Nowledge Mem across four coordinated artifacts:

1. **Engineering worksheet** — `release-records/<version>/release-notes-worksheet.md`
   (internal commit audit + include/exclude log in `mem-releases`).
2. **Public changelog & updater feed** — `nowledge-mem/data/changelog.ts` and
   `nowledge-mem/data/changelog-ja.json` in `nowledge-co/nowledge-labs-website`
   (powers `https://mem.nowledge.co/changelog` and `/api/changelog/release-notes`).
3. **GitHub GA release body** — `release-records/<version>/ga-release-body.md`.
4. **Slack GA announcement** — `release-records/<version>/announcements/slack-ga/message.txt`.

Read [references/style-and-filter.md](references/style-and-filter.md) for the
include/exclude filter, breaking-change placement, link policy, and 4-locale
standards. Use [references/templates.md](references/templates.md) for exact
output shapes.

## Required Inputs

Confirm or inspect these before drafting:

- **Target version:** `<x.y.z>` (SemVer, no `v` prefix inside data files).
- **Frozen source commit:** full 40-char `RELEASE_SHA` on `nowledge-co/mem`.
- **Previous published GA tag:** `v<prev>` — must be the last **published** GA
  with a dated Changelog entry, never a withheld or unreleased version.
- **Local checkouts:** `mem-releases`, `mem`, and canonical
  `nowledge-co/nowledge-labs-website` (never edit the mirror repo directly).
- **Cloud scope confirmation:** omit Cloud-only features unless the release
  owner explicitly scopes them into this App release.

## Workflow

### 1. Audit the exact commit range

Inspect the complete frozen range in `nowledge-co/mem`. Never draft from commit
subject lines alone—read actual diffs and PR fragments.

```bash
git -C <mem-repo> log "v<prev>..<RELEASE_SHA>" --oneline --no-merges
git -C <mem-repo> diff --stat "v<prev>..<RELEASE_SHA>" -- changelog/ nmem-rs/crates/nmem-server/src/assets/openapi.json
```

Rules:
- Every published bullet must trace back to a real commit inside
  `v<prev>..<RELEASE_SHA>`. If you cannot name the commit, drop the bullet.
- Never copy items from the previous release entry as a template.
- Check whether `nmem-rs/crates/nmem-server/src/assets/openapi.json` changed. If
  it changed, plan OpenAPI sync in step 3.

### 2. Write the engineering worksheet

Create `release-records/<version>/release-notes-worksheet.md` using the
worksheet template in [references/templates.md](references/templates.md).

Classify every merged PR into one bucket with a one-line reason:
- `Highlight + Changelog`
- `Changelog`
- `Exclude (internal)`

Consolidate multiple PRs that deliver one cohesive user-visible change into a
single item. Keep internal HawDB plumbing, React console warnings, RC-only
build stamps, pure refactors, and routine dependency bumps in the worksheet—do
not leak them into public copy.

### 3. Draft the canonical website entry

Edit only data files in `nowledge-co/nowledge-labs-website` (no frontend
component, style, or routing edits in a release-note PR):

- Insert the new entry at the **top** of `changelog` in
  `nowledge-mem/data/changelog.ts` with `date: "Unreleased"`.
- Add the matching `version` entry at the **top** of `changelog` in
  `nowledge-mem/data/changelog-ja.json` with identical `highlights` length and
  `changes` group/item indices.

Apply these quality gates while writing (details in
[references/style-and-filter.md](references/style-and-filter.md)):
- **Breaking changes / removals / required actions FIRST** — top of `highlights`
  with `Breaking:` / `Removed:` / `Action required:` prefix, plus migration path
  and docs link. Never bury a removal inside `improved`.
- **Desktop Check for Updates fit** — write 3–5 concise `highlights`; the first
  4 populate `/api/changelog/release-notes` by default.
- **User value + next step** — state what changed for the user, where to find
  or enable it (`Settings → ...`), and populate `ChangeItem.link` with verified
  `/docs/...` routes for major features, integrations, CLI/MCP/API changes, and
  migrations.
- **API / MCP / CLI precision** — name exact endpoints, `nmem` commands/flags,
  or MCP tools and note prior vs. new behavior.
- **4-locale parity** — `en`, `zh` (native Simplified Chinese), `zh-tw`
  (idiomatic Traditional Chinese), and `ja` (follow website's
  `japanese-tech-writing` skill when available).

If OpenAPI changed, synchronize it in the canonical website repo against the
exact merged `RELEASE_SHA`:

```bash
node scripts/sync-mem-openapi.mjs --repo <mem-repo> --ref <RELEASE_SHA>
pnpm --dir nowledge-mem run generate:docs
node scripts/sync-mem-openapi.mjs --check
```

### 4. Validate locally before opening the PR

Run the deterministic validator from `mem-releases`:

```bash
node .agents/skills/write-release-notes/scripts/validate_release_notes.mjs \
  --version <x.y.z> \
  --website <website-repo> \
  --expect-unreleased
```

Then run website typecheck (and Mem's coverage helper if available):

```bash
pnpm --dir <website-repo>/nowledge-mem exec tsc --noEmit
# Optional when mem checkout is present:
<mem-repo>/scripts/changelog-coverage.sh <x.y.z> <website-repo>/nowledge-mem/data/changelog.ts
```

Fix every reported error and review every warning before opening the PR in
`nowledge-co/nowledge-labs-website`.

### 5. Publish and read back BEFORE package distribution

After the website PR merges to `nowledge-co/nowledge-labs-website:main`:

1. Have a maintainer synchronize the deployment mirror via `deploy.yml` and wait
   for Vercel deployment completion.
2. Read back the live endpoints and save evidence in `release-records/<version>/`:

```bash
curl -fsS "https://mem.nowledge.co/api/changelog/release-notes?version=<x.y.z>" | jq '{version,date,title,found}'
curl -fsS "https://mem.nowledge.co/api/changelog/entries?limit=3" | jq '.entries[] | {version,date}'
```

Do not start package distribution until the public Changelog readback succeeds.

### 6. Generate GitHub GA body and Slack announcement

Derive both files directly from the verified canonical entry using
[references/templates.md](references/templates.md):

- `release-records/<version>/ga-release-body.md` — include provenance,
  `## Breaking Changes & Action Required` (if any), `## Highlights`, tight
  categorized lists (no stray blank lines between consecutive bullets), and full
  `https://mem.nowledge.co/docs/...` links.
- `release-records/<version>/announcements/slack-ga/message.txt` — concise
  highlights, verified channel summary, explicit pending/deferred channel status
  (e.g., iOS Beta App Review, CUDA), and canonical links.

Validate the GA body with the same script:

```bash
node .agents/skills/write-release-notes/scripts/validate_release_notes.mjs \
  --version <x.y.z> \
  --website <website-repo> \
  --ga-body release-records/<version>/ga-release-body.md
```

### 7. Post-GA: stamp UTC publication date and verify live

Only after the stable GitHub Release is published (`draft: false`,
`prerelease: false`), run from `mem-releases`:

```bash
node scripts/date-ga-changelog.mjs <x.y.z> <website-repo>
```

Re-validate without `--expect-unreleased`, merge the website-only date PR, sync
and deploy the mirror, then read back **both** endpoints (the argument-less call
is mandatory because `?version=` ignores `Unreleased`):

```bash
curl -fsS https://mem.nowledge.co/api/changelog/release-notes | jq '{version,date}'
curl -fsS 'https://mem.nowledge.co/api/changelog/entries?limit=1' | jq '.entries[0] | {version,date}'
```

## Guardrails (Failure Modes to Prevent)

- **Forgetting post-GA dating:** leaving `date: "Unreleased"` shows "Coming
  next" on the site and makes `/api/changelog/release-notes` serve the **old**
  version to Desktop Check for Updates.
- **Testing only `?version=<x.y.z>` after GA:** `?version=` bypasses
  `getLatestPublishedChangelog()` and returns `found: true` even when `date` is
  still `Unreleased`. Always verify the argument-less endpoint post-GA.
- **Exposing a withheld version:** never leave an unshipped version in public
  `changelog.ts`; relabel its draft to the version that actually ships.
- **Leaking engineering noise:** keep PR numbers, SHAs, React key warnings,
  RC-only version stamps, and opaque storage plumbing inside
  `release-notes-worksheet.md`.
- **Broken `changelog-ja.json` alignment:** website localization merges Japanese
  text by array index (`changes[i].items[j]`); mismatched counts silently shift
  translations onto the wrong bullets. Always run `validate_release_notes.mjs`.
