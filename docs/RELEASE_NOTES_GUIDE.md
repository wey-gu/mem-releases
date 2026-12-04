# Nowledge Mem Release Notes & Changelog Standard

This guide defines how Nowledge Mem writes, structures, reviews, and publishes
release notes and changelogs across the release pipeline. It adapts
[Mintlify's release notes and changelog practices](https://www.mintlify.com/library/how-to-write-release-notes)
to Nowledge Mem's multi-surface release architecture (`nowledge-co/mem`,
`nowledge-co/nowledge-labs-website`, and `wey-gu/mem-releases`).

## 1. Release notes vs. changelog vs. engineering worksheet

Keep each publishing surface focused on its own audience and job. Do not dump
an engineering commit audit verbatim into user-facing release notes.

| Surface | Canonical location | Primary readers | Scope & style |
| --- | --- | --- | --- |
| **Engineering worksheet** | `mem-releases/release-records/<version>/release-notes-worksheet.md` | Release operator, engineering | Complete `v<prev>..RELEASE_SHA` PR audit, internal refactors, RC build notes, HawDB internals, and explicit include/exclude decisions. Never published verbatim. |
| **Product PR fragment** | `nowledge-co/mem/changelog/<pr>.md` | Release author | 1–3 lines written while context is fresh: user-visible change, affected surface/endpoint, and any migration requirement. Raw input, edited before publishing. |
| **Public changelog** | `nowledge-co/nowledge-labs-website`: `nowledge-mem/data/changelog.ts` + `changelog-ja.json` (`https://mem.nowledge.co/changelog`) | Users, developers, integrators, support, AI tools | Chronological, versioned record across 4 locales (`en`, `zh`, `zh-tw`, `ja`). Structured by category (`added`, `improved`, `fixed`, `platform`), scannable, and linked to docs. |
| **Release notes (Highlights & distribution)** | `highlights` in `changelog.ts` (served by `/api/changelog/release-notes` for Desktop Check for Updates), GitHub GA body (`ga-release-body.md`), and Slack GA announcement | End users, admins, community | Benefit-led, action-oriented summary for one release: what changed, why it matters, any required action, and where to go next. |

### Ownership and ordering invariants

These rules align with `AGENTS.md` and `RELEASE_SOP.md`:

- **Single authored source:** `nowledge-co/nowledge-labs-website` owns public
  release notes, translations, and publication dates. Never edit the mirror
  repository directly.
- **Website before packages:** Deploy and publicly read back
  `https://mem.nowledge.co/changelog` and
  `https://mem.nowledge.co/api/changelog/release-notes?version=<x.y.z>` before
  starting package distribution.
- **Data-only website edits:** Routine release-note PRs edit data files only
  (`changelog.ts`, `changelog-ja.json`). Do not mix frontend component, style,
  or routing changes into a release-note update.
- **Post-GA UTC dating:** Author new entries with `date: "Unreleased"`. Only
  after the stable GitHub Release is published, run
  `node scripts/date-ga-changelog.mjs <x.y.z> /path/to/website` to stamp the
  actual UTC GA date.

## 2. Core writing rules

### Lead with user value, not implementation

Start every item with the outcome or behavior users actually notice. Add
technical detail only when it helps users configure, debug, or migrate.

Never include PR numbers, Jira/issue IDs, commit SHAs, branch names, internal
codenames, or developer-only console/lint noise in public copy.

| Style | Example | Why |
| --- | --- | --- |
| **Avoid** (internal plumbing) | *Graph retires Source move proofs in rollback writers so a rollback no longer leaves stale move evidence.* | Describes internal writer mechanics; users cannot tell what improved. |
| **Avoid** (dev-only / RC noise) | *Stats overview cards no longer produce duplicate React key warnings; labels and values are unchanged.* | Zero visible user impact; keep in engineering worksheet. |
| **Avoid** (RC-only build detail) | *Signed Desktop release candidates embed their full RC version.* | Internal release engineering detail; irrelevant to GA users. |
| **Avoid** (buried removal) | *(Inside `Improved`)* *The separate Skill assistant is removed. Create and refine Skills in AI Now.* | A workflow removal must never be hidden mid-list under `Improved`. |
| **Prefer** (clear impact + action) | **Removed:** *The standalone Skill assistant has been replaced by AI Now. Create and refine Skills directly in AI Now; all existing Skills, versions, and pending proposals are preserved.* + doc link | Leads with the breaking/removal signal, reassures on data safety, and states the new path. |
| **Prefer** (user-facing fix) | *`nmem t sync --from claude-code` now imports conversations containing images, attachments, or legacy side-chat turns instead of rejecting them.* | Names the exact command, what failed before, and what works now. |

### Put breaking changes, removals, and required actions first

Any change that removes a UI/workflow, changes default behavior in an
incompatible way, breaks an API/MCP/CLI contract, or requires user/admin
migration must appear at the **top** of the release notes—never buried inside
`Improved` or `Fixed`.

Every breaking or deprecation item must include:

1. A clear label (`Breaking:`, `Action required:`, `Removed:`, or `Deprecated:`).
2. The exact affected surface, setting, CLI command, MCP tool, or API endpoint.
3. The concrete migration or replacement path (and deadline/removal version if applicable).
4. A link to the relevant documentation or migration guide.

> **Current website schema note:** `ChangelogEntry.changes` currently supports
> `"added" | "improved" | "fixed" | "platform"`. Without changing website
> frontend code during a release, surface breaking or removal items by:
> 1. Placing them first in `highlights` with an explicit `Breaking:` /
>    `Removed:` / `Action required:` prefix.
> 2. Placing them first in the matching `changes` group with the same prefix
>    (and using `changelogNotices` only for urgent cross-release warnings).
> 3. Giving them a dedicated `## Breaking Changes & Action Required` section at
>    the top of `ga-release-body.md` and the Slack GA announcement.

### Show the next step and link to documentation

Do not stop at announcing that a capability exists. Tell the reader where to
find or enable it, and attach a link so they can act immediately.

- Populate `ChangeItem.link` (e.g., `"/docs/..."`) in `changelog.ts` for every
  major new feature, new connector/integration, CLI/MCP/API change, preview
  flag, or migration step.
- In GitHub Releases and Slack announcements, expand internal `/docs/...` paths
  to full `https://mem.nowledge.co/docs/...` URLs.
- Follow the website OpenAPI language policy: localized entries (`zh`, `zh-tw`,
  `ja`) link directly to the English OpenAPI reference pages.

### Keep Desktop Check for Updates crisp (`highlights`)

`/api/changelog/release-notes` reads `highlights` first and defaults to
`limit=4` (max `8`) to populate Desktop's in-app Check for Updates prompt.

- Write **3 to 5** `highlights` per release.
- Put the most impactful user-facing change (or any breaking/action-required
  notice) within the **first 4 items**.
- Keep each highlight self-contained, scannable in one breath (ideally 1–2 short
  sentences, under ~180 characters in English), and rewritten as a crisp summary
  rather than a wall of text copied blindly from deep bullets.

### What belongs where (include vs. exclude filter)

| Change type | Public Changelog | Release Highlights / GA Summary | Engineering Worksheet |
| --- | --- | --- | --- |
| New user-facing feature, integration, or CLI/MCP/API capability | **Yes** (`added`) | **Yes** (if high impact) | Yes |
| Breaking change, workflow removal, deprecation, or required migration | **Yes** (top-flagged) | **Yes** (top-flagged) | Yes |
| Meaningful UX, performance, or reliability improvement users feel | **Yes** (`improved`) | Top 1–2 only | Yes |
| User-observable bug fix (crash, data loss, sync/search/update error) | **Yes** (`fixed`) | Only major fixes | Yes |
| Packaging, OS compatibility, installer/updater, Docker, Mobile, or protocol change | **Yes** (`platform`) | Only when user-impacting | Yes |
| Opt-in Labs / preview feature | **Yes** (state default-off & how to enable) | Optional callout (note preview status) | Yes |
| Internal storage/HawDB shadow plumbing with no visible UX change | **No** (summarize only if it fixes a user-facing reliability issue) | **No** | **Yes** |
| Pure refactors, test/CI changes, Bazel/Cargo build tweaks, RC-only stamps | **No** | **No** | **Yes** |
| Developer console warnings (e.g., React keys) with unchanged UI behavior | **No** | **No** | **Yes** |
| Routine dependency bumps with no user-visible fix or security impact | **No** | **No** | **Yes** |

### Formatting, terminology, and four-language consistency

- **UI paths:** Always use `→` with spaces (e.g., `Settings → Connectors`,
  `Settings → Labs`). Do not mix `>` and `→` in the same release.
- **Code & commands:** Wrap CLI commands, flags, endpoints, and config keys in
  backticks (e.g., `` `nmem t sync --from claude-code` ``, `` `GET /health/details` ``).
- **Canonical product names:** Keep product names consistent across all locales:
  `Nowledge Mem`, `Nowledge Cloud`, `AI Now`, `Spaces`, `Threads`, `Memories`,
  `Sources`, `Artifacts`, `Skills`, `Bridge`, `Connectors`, `Labs`, `nmem`.
- **Natural localization (`en`, `zh`, `zh-tw`, `ja`):**
  - Chinese (`textZh`, `textZhTw`) must read like native product writing, not
    literal word-for-word translation (see `nowledge-labs-website/DOCS_QUALITY_GUIDE.md`).
  - Traditional Chinese (`textZhTw`) must use natural Taiwan/Traditional terms
    (e.g., 訊息, 搜尋, 快取, 連線, 本機, 復原), not mechanical character conversion.
  - Japanese (`changelog-ja.json`) must follow the website repository's
    `japanese-tech-writing` skill and stay structurally aligned with
    `changelog.ts` (matching version, highlights, and category/item indices).

## 3. Repeatable 6-step release notes workflow

1. **Gather everything shipped:** Inspect the full frozen range
   `v<previous-published-version>..RELEASE_SHA`, merged PRs,
   `nowledge-co/mem/changelog/*.md` fragments, OpenAPI diff
   (`nmem-rs/crates/nmem-server/src/assets/openapi.json`), and incident/support
   notes. Write the raw inventory to
   `release-records/<version>/release-notes-worksheet.md`.
2. **Filter out internal noise:** Mark each PR in the worksheet as
   `Highlight + Changelog`, `Changelog`, or `Exclude (internal)` with a brief
   reason. Consolidate multiple related PRs that ship one cohesive user change
   into a single crisp item instead of listing five implementation subtasks.
3. **Categorize consistently:** Sort surviving items into:
   - Breaking Changes / Action Required (if any — placed first)
   - `added` — new capabilities users can now use
   - `improved` — enhancements to existing features, UX, speed, or reliability
   - `fixed` — user-visible bugs resolved
   - `platform` — installer, updater, OS, Docker, mobile, CLI, or API/MCP
     compatibility changes
4. **Write with impact, action, and technical precision:**
   - Draft `title` (short, theme-led, under ~70 chars) and `description` (1–2
     sentences summarizing the release's core value).
   - Draft 3–5 `highlights` suitable for Desktop's Check for Updates dialog.
   - For API, MCP, or CLI changes, name exact endpoints/commands/flags, explain
     prior vs. new behavior, and include migration steps.
5. **Attach docs links and localize:** Add `link` on major items, complete `en`,
   `zh`, `zh-tw` in `nowledge-mem/data/changelog.ts` and `ja` in
   `nowledge-mem/data/changelog-ja.json`. If OpenAPI changed, run
   `sync-mem-openapi.mjs` against `RELEASE_SHA` in the canonical website repo.
6. **Review, publish, read back, and date:**
   - Pass the Pre-Publish Review Checklist (Section 5) before merging the
     website PR.
   - Wait for mirror sync and production deploy, then read back
     `https://mem.nowledge.co/changelog` and
     `https://mem.nowledge.co/api/changelog/release-notes?version=<x.y.z>`
     before distributing packages.
   - Generate `ga-release-body.md` and the Slack GA announcement from the
     verified canonical entry.
   - After publishing the stable GitHub Release, stamp the UTC GA date with
     `scripts/date-ga-changelog.mjs` and verify live readback again.

## 4. Standard templates

### Template A: Website canonical entry (`nowledge-mem/data/changelog.ts`)

```ts
  {
    version: "0.10.X",
    date: "Unreleased", // Stamped to YYYY-MM-DD (UTC) after GA via date-ga-changelog.mjs
    title: "<Short theme-led headline, <= 70 chars>",
    description: "<1-2 sentences on the most important user outcomes in this release.>",
    type: "patch", // "major" | "minor" | "patch" | "hotfix"
    highlights: [
      // If breaking changes or removals exist, list them FIRST:
      // {
      //   text: "Breaking: <What changed/removed>. <Exact replacement or migration step>.",
      //   textZh: "重要变更：<变更或移除内容>。<迁移或替代方式>。",
      //   textZhTw: "重要變更：<變更或移除內容>。<遷移或替代方式>。",
      //   link: "/docs/<migration-or-feature-path>",
      // },
      {
        text: "<Feature or outcome>: <User benefit>. <Where to find/enable it>.",
        textZh: "<功能或结果>：<用户收益>。<入口或启用方式>。",
        textZhTw: "<功能或結果>：<使用者效益>。<入口或啟用方式>。",
        link: "/docs/<feature-path>",
      },
      // 3-5 items total; first 4 appear by default in Desktop Check for Updates.
    ],
    changes: [
      {
        category: "added",
        items: [
          {
            text: "<Feature name>: <What it does and why it helps>. <Where to find or enable it>.",
            textZh: "<功能名>：<能力与价值>。<入口或启用方式>。",
            textZhTw: "<功能名>：<能力與價值>。<入口或啟用方式>。",
            link: "/docs/<feature-path>",
          },
        ],
      },
      {
        category: "improved",
        items: [
          {
            text: "<Area>: <What changed and how the experience is better>.",
            textZh: "<模块>：<变更内容与体验提升>。",
            textZhTw: "<模組>：<變更內容與體驗提升>。",
          },
        ],
      },
      {
        category: "fixed",
        items: [
          {
            text: "<User-visible problem that was broken, now resolved>.",
            textZh: "<原先影响用户的问题现已修复>。",
            textZhTw: "<原先影響使用者的問題現已修復>。",
          },
        ],
      },
      // Include "platform" only when packaging, OS, updater, Docker, Mobile,
      // CLI distribution, or API/MCP compatibility changed.
      {
        category: "platform",
        items: [
          {
            text: "<Platform/CLI/API surface>: <Compatibility, packaging, or endpoint change>.",
            textZh: "<平台/CLI/API 表面>：<兼容性、打包或接口变更>。",
            textZhTw: "<平台/CLI/API 表面>：<相容性、打包或介面變更>。",
            link: "/docs/<reference-path>",
          },
        ],
      },
    ],
  },
```

Ensure `nowledge-mem/data/changelog-ja.json` has the matching `version` entry
with aligned `title`, `description`, `highlights`, and `changes` indices.

### Template B: API, MCP, and CLI change bullets

When a release changes HTTP endpoints, OpenAPI schemas, MCP tools, or `nmem`
CLI flags/outputs, include exact technical identifiers so developers and AI
tools can act without reading source code:

```markdown
- **Breaking:** `<METHOD /path or nmem command>`: <What changed (renamed, removed,
  new required parameter, response shape)>. Action required by <version/date if applicable>.
  Migration: <exact replacement command/field>. See [API Reference](/docs/reference/...).
- **Added:** `<METHOD /path or nmem command>`: <What it enables>. Example: `<short flag or param>`.
  See [Docs](/docs/...).
- **Improved:** `<Endpoint or command>`: <Observable change in limits, behavior, or response>.
- **Fixed:** `<Endpoint or command>`: <Incorrect behavior now corrected, noting any client-visible
  response or exit-code change>.
- **Deprecated:** `<Endpoint, field, or flag>`: Deprecated as of v<X.Y.Z>; planned removal in
  v<X.Y.Z>. Use `<replacement>` instead.
```

### Template C: GitHub GA release body (`release-records/<version>/ga-release-body.md`)

Keep Markdown formatting tight and consistent (no blank lines between bullets
within the same list). Omit empty sections.

```markdown
# Nowledge Mem <X.Y.Z>

<1-2 sentence release summary matching `description` in the canonical changelog.>

- **Source:** `nowledge-co/mem@<RELEASE_SHA>`
- **Provenance:** Promoted from accepted `<X.Y.Z>` RC<N> artifacts without rebuilding.
- **Full changelog (EN / 简体 / 繁體 / 日本語):** https://mem.nowledge.co/changelog#<X.Y.Z>

## Breaking Changes & Action Required
<!-- Include ONLY if breaking changes, workflow removals, or migrations exist. -->
- **<Breaking/Removed/Action required>:** <Affected feature/endpoint/command>. <Exact migration step>. ([Guide](https://mem.nowledge.co/docs/...))

## Highlights

- <Highlight 1 — user value + next step> ([Docs](https://mem.nowledge.co/docs/...))
- <Highlight 2 — user value + next step>
- <Highlight 3 — user value + next step>

## Added

- <User-facing addition>

## Improved

- <User-facing improvement>

## Fixed

- <User-facing fix>

## Platform

- <Installer, updater, OS, Docker, Mobile, CLI, or API/MCP compatibility change>

---

[Documentation](https://mem.nowledge.co/docs) · [API Reference](https://mem.nowledge.co/docs/reference) · [Full Changelog](https://mem.nowledge.co/changelog)
```

### Template D: Slack / community GA announcement (`release-records/<version>/announcements/slack-ga/message.txt`)

```text
*Nowledge Mem <X.Y.Z> GA is live* — <YYYY-MM-DD>

<!-- Include ONLY when applicable:
*Action required*
• <One-line breaking change + migration pointer>
-->

*Highlights*
• <Highlight 1>
• <Highlight 2>
• <Highlight 3>
• <Highlight 4>

<!-- Optional one-line preview/opt-in note if relevant -->

*Delivery verified*
<Concise factual summary of verified channels: Desktop installers & Check for Updates (6 platforms), Docker, PyPI `nmem-cli`, Android APK, etc.>

<!-- List any deferred or pending channels explicitly, e.g.:
*iOS*: <Exact TestFlight / Apple Beta App Review status>
*CUDA*: <Deferred / verified status>
-->

<https://github.com/wey-gu/mem-releases/releases/tag/v<X.Y.Z>|Release and downloads> · <https://mem.nowledge.co/changelog#<X.Y.Z>|Full release notes (4 languages)> · <https://pypi.org/project/nmem-cli/<X.Y.Z>/|PyPI nmem-cli>
```

### Template E: Product PR fragment (`nowledge-co/mem/changelog/<pr>.md`)

Write 1–3 sentences when opening a user-visible PR so release authors do not
have to reverse-engineer intent from diffs later:

```markdown
<!-- Optional prefix if breaking/deprecated: Breaking: / Removed: / Deprecated: -->
<Affected user surface or CLI/API/MCP command>: <What changed for the user and why it matters>.
<Optional next step: where to find/enable it, migration path, or target /docs/... page.>
```

## 5. Pre-publish review checklist

Verify every item before merging the release-note PR in
`nowledge-co/nowledge-labs-website`:

- [ ] **Full range audited:** Every merged PR in `v<prev>..RELEASE_SHA` is accounted for in `release-records/<version>/release-notes-worksheet.md` with an explicit include/exclude decision.
- [ ] **Breaking changes first:** Any removal, incompatible change, or required migration appears at the top of `highlights` (and `ga-release-body.md`) with a clear label, replacement path, and link—never buried in `improved` or `fixed`.
- [ ] **No internal noise:** Zero PR numbers, issue IDs, commit SHAs, internal refactors, dev console warnings, RC-only build flags, or opaque storage internals appear in public copy.
- [ ] **Actionable with docs links:** Every major new feature, integration, preview flag, API/MCP/CLI change, or migration tells users what to do next and sets `ChangeItem.link` to a valid `/docs/...` route.
- [ ] **Desktop updater ready:** `highlights` has 3–5 concise, self-contained items, with the top 4 accurately representing the release for `/api/changelog/release-notes`.
- [ ] **API/CLI precision:** Any HTTP API, OpenAPI, MCP, or `nmem` CLI change names exact endpoints/commands/flags; if OpenAPI changed, `sync-mem-openapi.mjs --check` passes for `RELEASE_SHA`.
- [ ] **Consistent formatting & 4-locale parity:** UI paths use `→`, product names are consistent, `en`/`zh`/`zh-tw` in `changelog.ts` and `ja` in `changelog-ja.json` are complete, aligned by index, and read naturally.
- [ ] **Pre-GA metadata & boundary:** `date` is `"Unreleased"` until post-GA dating; the website PR modifies data files only (no unrelated frontend/style edits).
