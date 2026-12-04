# Style, Filtering & Localization Reference

Use this reference alongside [SKILL.md](../SKILL.md) and the full policy in
`docs/RELEASE_NOTES_GUIDE.md`.

## Contents

- [Include vs. Exclude Filter](#include-vs-exclude-filter)
- [Before & After Examples](#before--after-examples)
- [Breaking Changes & Deprecations](#breaking-changes--deprecations)
- [Desktop Check for Updates (`highlights`)](#desktop-check-for-updates-highlights)
- [Documentation Link Policy](#documentation-link-policy)
- [Formatting & Four-Locale Standards](#formatting--four-locale-standards)

## Include vs. Exclude Filter

| Change type | Public Changelog (`changelog.ts`) | Highlights / GA Summary | Engineering Worksheet |
| --- | --- | --- | --- |
| New user-facing feature, integration, CLI/MCP/API capability | **Yes** (`added`) | **Yes** (if high impact) | Yes |
| Breaking change, workflow removal, deprecation, required migration | **Yes** (top-flagged) | **Yes** (top-flagged) | Yes |
| Meaningful UX, performance, or reliability win users feel | **Yes** (`improved`) | Top 1–2 only | Yes |
| User-observable bug fix (crash, data loss, sync/search/update error) | **Yes** (`fixed`) | Major fixes only | Yes |
| Packaging, OS/installer/updater, Docker, Mobile, CLI, or protocol compatibility | **Yes** (`platform`) | Only if user-impacting | Yes |
| Opt-in Labs / preview feature | **Yes** (state default-off + how to enable) | Optional note (call out preview) | Yes |
| Cloud-only feature not authorized for this App release | **No** | **No** | Yes (note excluded) |
| Internal HawDB shadow/mirror/rollback plumbing with no visible UX change | **No** (summarize only if it fixes a user-facing reliability issue) | **No** | **Yes** |
| Pure refactors, CI/test changes, Bazel/Cargo build tweaks, RC-only stamps | **No** | **No** | **Yes** |
| Dev console warnings (e.g., React duplicate keys) with unchanged UI | **No** | **No** | **Yes** |
| Routine dependency bumps with no user-visible fix or security impact | **No** | **No** | **Yes** |

## Before & After Examples

- **Drop internal dev/RC noise:**
  - *Avoid:* "Stats overview cards no longer produce duplicate React key warnings; labels and values are unchanged." -> Keep in worksheet only.
  - *Avoid:* "Signed Desktop release candidates embed their full RC version." -> Keep in worksheet only.
- **Reframe implementation into user value:**
  - *Avoid:* "The budget was dropped before it reached the provider, so the retry asked for the same amount and failed the same way."
  - *Prefer:* "Answers from reasoning models are no longer cut short."
- **Elevate removals out of `Improved`:**
  - *Avoid (inside `improved`):* "The separate Skill assistant is removed. Create and refine Skills in AI Now."
  - *Prefer (top of `highlights` + `Breaking Changes`):* "Removed: The standalone Skill assistant has been replaced by AI Now. Create and refine Skills directly in AI Now; all existing Skills, versions, and pending proposals remain intact." + `/docs/ai-now` link.
- **Add next step + docs link:**
  - *Avoid:* "Webhook retries are now configurable."
  - *Prefer:* "Configure webhook retry policies in Settings → Connectors to prevent dropped events." + `/docs/...` link.

## Breaking Changes & Deprecations

Every breaking change, removal, incompatible CLI/MCP/API change, or required
action must state:
1. Explicit label: `Breaking:`, `Removed:`, `Action required:`, or `Deprecated:`.
2. Affected UI surface, setting, CLI command, MCP tool, or API endpoint.
3. Exact migration or replacement path (and deadline/removal version if any).
4. Link to the relevant documentation or migration guide.

Because `ChangelogEntry.changes` currently allows only
`"added" | "improved" | "fixed" | "platform"`:
- Place breaking/removal items **first** in `highlights` with the explicit prefix.
- Place them **first** in the matching `changes` group with the same prefix.
- Give them a dedicated `## Breaking Changes & Action Required` section at the
  top of `ga-release-body.md` and `*Action required*` in Slack GA.

## Desktop Check for Updates (`highlights`)

`/api/changelog/release-notes` reads `highlights` first and defaults to
`limit=4` (max `8`):
- Author **3 to 5** `highlights` per release.
- Put the most impactful changes (and any breaking/action-required notice) in
  the **first 4 items**.
- Keep each highlight self-contained, 1–2 crisp sentences (target <= 180 chars
  in English). Summarize cleanly instead of pasting multi-clause paragraphs.

## Documentation Link Policy

- Populate `ChangeItem.link` (e.g., `"/docs/ai-now"`, `"/docs/cli"`,
  `"/docs/integrations/claude-code"`) for every major new feature, integration,
  preview flag, API/MCP/CLI change, or migration.
- Verify every internal `/docs/...` path resolves to a real page under
  `nowledge-mem/content/docs/` before committing (`validate_release_notes.mjs`
  checks this automatically).
- In `ga-release-body.md` and Slack announcements, expand `/docs/...` to
  `https://mem.nowledge.co/docs/...`.
- OpenAPI reference pages are English-only; localized entries link directly to
  the English API reference.

## Formatting & Four-Locale Standards

- **UI paths:** Always use `→` with spaces (`Settings → Connectors`,
  `Settings → Labs`). Never use `Settings > Connectors`.
- **Code & commands:** Wrap CLI commands, flags, endpoints, and config keys in
  backticks (e.g., `` `nmem t sync --from claude-code` ``).
- **Canonical product names:** Keep consistent across locales: `Nowledge Mem`,
  `Nowledge Cloud`, `AI Now`, `Spaces`, `Threads`, `Memories`, `Sources`,
  `Artifacts`, `Skills`, `Bridge`, `Connectors`, `Labs`, `nmem`.
- **Localization quality:**
  - `textZh`: Natural Simplified Chinese product copy—never stiff literal
    translation.
  - `textZhTw`: Natural Traditional Chinese terms (訊息, 搜尋, 快取, 連線, 本機,
    復原), not mechanical character conversion.
  - `changelog-ja.json`: Follow `nowledge-labs-website/.agents/skills/japanese-tech-writing/SKILL.md`
    and keep exact structural parity (`highlights.length` and every
    `changes[i].items.length`) with `changelog.ts`.
