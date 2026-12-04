# Release Notes & Changelog Templates

Copy the matching template and delete sections that do not apply.

## Contents

- [Engineering Worksheet](#engineering-worksheet)
- [Website Canonical Entry (`changelog.ts` + `changelog-ja.json`)](#website-canonical-entry-changelogts--changelog-jajson)
- [API, MCP, and CLI Bullet Patterns](#api-mcp-and-cli-bullet-patterns)
- [GitHub GA Release Body (`ga-release-body.md`)](#github-ga-release-body-ga-release-bodymd)
- [Slack GA Announcement (`message.txt`)](#slack-ga-announcement-messagetxt)
- [Mem PR Fragment (`changelog/<pr>.md`)](#mem-pr-fragment-changelogprmd)

## Engineering Worksheet

Save to `release-records/<version>/release-notes-worksheet.md`:

```markdown
# Release Notes Worksheet — Nowledge Mem <X.Y.Z>

- **Previous published GA:** `v<prev>` (`<prev-date>`)
- **Frozen source:** `nowledge-co/mem@<RELEASE_SHA>`
- **OpenAPI changed:** `yes` / `no` (digest: `<sha256>`)
- **Cloud scope authorized:** `no` / `yes (scope: ...)`

## Commit & PR Classification

| Commit / PR | Decision | Category | User-facing note or exclusion reason |
| --- | --- | --- | --- |
| `<sha>` (#1234) | Highlight + Changelog | added | <Draft user-facing note + /docs/... link> |
| `<sha>` (#1235) | Changelog | fixed | <Draft user-facing fix> |
| `<sha>` (#1236) | Exclude (internal) | — | Internal HawDB shadow replay cleanup; no user-visible change |

## Breaking Changes / Migrations

- None (or list exact surface, migration steps, and docs link).
```

## Website Canonical Entry (`changelog.ts` + `changelog-ja.json`)

Insert at the top of `changelog` in `nowledge-mem/data/changelog.ts`:

```ts
  {
    version: "0.10.X",
    date: "Unreleased",
    title: "<Short theme-led headline, <= 70 chars>",
    description: "<1-2 sentences on the most important user outcomes in this release.>",
    type: "patch", // "major" | "minor" | "patch" | "hotfix"
    highlights: [
      // Place any Breaking / Removed / Action required item FIRST:
      // {
      //   text: "Breaking: <What changed/removed>. <Replacement or migration step>.",
      //   textZh: "重要变更：<变更或移除内容>。<迁移或替代方式>。",
      //   textZhTw: "重要變更：<變更或移除內容>。<遷移或替代方式>。",
      //   link: "/docs/<migration-or-feature-path>",
      // },
      {
        text: "<Outcome>: <User benefit>. <Where to find or enable it>.",
        textZh: "<结果>：<用户收益>。<入口或启用方式>。",
        textZhTw: "<結果>：<使用者效益>。<入口或啟用方式>。",
        link: "/docs/<feature-path>",
      },
    ],
    changes: [
      {
        category: "added",
        items: [
          {
            text: "<Feature>: <What it does and why it helps>. <How to access it>.",
            textZh: "<功能>：<能力与价值>。<使用入口>。",
            textZhTw: "<功能>：<能力與價值>。<使用入口>。",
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
            text: "<What was broken for users, now resolved>.",
            textZh: "<原先影响用户的问题现已修复>。",
            textZhTw: "<原先影響使用者的問題現已修復>。",
          },
        ],
      },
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

Insert the structurally matching entry at the top of `changelog` in
`nowledge-mem/data/changelog-ja.json`:

```json
    {
      "version": "0.10.X",
      "title": "<Japanese title>",
      "description": "<Japanese description>",
      "highlights": [
        { "text": "<Japanese highlight 1 matching index 0>" }
      ],
      "changes": [
        {
          "category": "added",
          "items": [
            { "text": "<Japanese item matching changelog.ts changes[0].items[0]>" }
          ]
        }
      ]
    }
```

## API, MCP, and CLI Bullet Patterns

```markdown
- Breaking: `<METHOD /path or nmem command>`: <What changed>. Action required by <version/date>. Migration: <exact replacement>.
- Added: `<METHOD /path or nmem command>`: <What it enables>. Example: `<flag or param>`.
- Improved: `<Endpoint or command>`: <Observable change in limits, behavior, or response>.
- Fixed: `<Endpoint or command>`: <Incorrect behavior now corrected, noting any response or exit-code change>.
- Deprecated: `<Endpoint, field, or flag>`: Deprecated as of v<X.Y.Z>; removal planned for v<X.Y.Z>. Use `<replacement>` instead.
```

## GitHub GA Release Body (`ga-release-body.md`)

Keep list items contiguous (no blank lines between consecutive `- ` items). Omit
empty sections.

```markdown
# Nowledge Mem <X.Y.Z>

<1-2 sentence summary matching `description` in the canonical changelog.>

- **Source:** `nowledge-co/mem@<RELEASE_SHA>`
- **Provenance:** Promoted from accepted `<X.Y.Z>` RC<N> artifacts without rebuilding.
- **Full changelog (EN / 简体 / 繁體 / 日本語):** https://mem.nowledge.co/changelog#<X.Y.Z>

## Breaking Changes & Action Required
<!-- Include ONLY if breaking changes, removals, or migrations exist. -->
- **<Breaking/Removed/Action required>:** <Affected surface>. <Exact migration step>. ([Guide](https://mem.nowledge.co/docs/...))

## Highlights

- <Highlight 1> ([Docs](https://mem.nowledge.co/docs/...))
- <Highlight 2>
- <Highlight 3>

## Added

- <User-facing addition>

## Improved

- <User-facing improvement>

## Fixed

- <User-facing fix>

## Platform

- <Platform, packaging, updater, Docker, Mobile, CLI, or API/MCP change>

---

[Documentation](https://mem.nowledge.co/docs) · [API Reference](https://mem.nowledge.co/docs/api) · [Full Changelog](https://mem.nowledge.co/changelog)
```

## Slack GA Announcement (`message.txt`)

```text
*Nowledge Mem <X.Y.Z> GA is live* — <YYYY-MM-DD>

*Highlights*
• <Highlight 1>
• <Highlight 2>
• <Highlight 3>
• <Highlight 4>

*Delivery verified*
<Factual summary of verified channels: Desktop installers & Check for Updates (6 platforms), Docker, PyPI `nmem-cli`, Android APK, etc.>

*iOS*: <Exact TestFlight / Apple Beta App Review status>
*CUDA*: <Deferred / verified status>

<https://github.com/wey-gu/mem-releases/releases/tag/v<X.Y.Z>|Release and downloads> · <https://mem.nowledge.co/changelog#<X.Y.Z>|Full release notes (4 languages)> · <https://pypi.org/project/nmem-cli/<X.Y.Z>/|PyPI nmem-cli>
```

## Mem PR Fragment (`changelog/<pr>.md`)

```markdown
<!-- Optional prefix: Breaking: / Removed: / Deprecated: -->
<Affected user surface or CLI/API/MCP command>: <What changed for the user and why it matters>.
<Optional next step: where to find/enable it, migration path, or /docs/... page.>
```
