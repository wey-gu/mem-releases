# Release Notes Worksheet — Nowledge Mem 0.10.139

- Previous published GA `v0.10.138` (2026-12-14)
- Frozen source `nowledge-co/mem@d0b1e2074bae3621a48908be68d7c28b1fd429f4`
- OpenAPI changed, SHA-256 `5b6c28e46868de412805e0816ebe7319a246450a446b2c04c3496cd3640263f6`
- Cloud excluded

## Commit & PR Classification

| Commit / PR | Decision | Category | Note or reason |
| --- | --- | --- | --- |
| `d0b1e2074b` (#14007) | Exclude (internal) | — | Test resource limits only. |
| `a7759af4f5` (#13835) | Changelog | improved | The nmem command line and MCP tools now tell you when a Memory or conversation has been saved but isn't searchable yet. Bulk imports also show how many Memories and conversations are still waiting to appear in search. |
| `266d072071` (#14013) | Exclude (internal) | — | Release version update. |
| `1c9457998f` (#13992) | Exclude (internal) | — | Test infrastructure outside the App release. |
| `398acabcf3` (#14004) | Exclude (internal) | — | Internal billing monitoring. |
| `cfefccf15a` (#13972) | Highlight + Changelog | improved | The Skills page opens with the Skills you use, most recent first. Search, filters, Import and Create are always in reach, and each card tells you whether the Skill is on, verified and used. |
| `d04e3a36f7` (#13954) | Changelog | fixed | When you use the keyboard, the Open Folder button now becomes visible as you tab to it. Press Space to open the folder without expanding or collapsing the surrounding section. |
| `6ebe706ca3` (#13917) | Changelog | improved | Conversation sync now distinguishes a busy service from an error that occurred after messages were saved. You can still see how many messages were saved and whether any repairs are pending. |
| `709c334af9` (#13933) | Exclude (internal) | — | Browser test fixtures only. |
| `c18e26465a` (#13738) | Highlight + Changelog | fixed | The conversation stays still while you drag to select text in an AI Now reply. The Selected row appears when you release the mouse button. |
| `91b3531fdc` (#13731) | Changelog | fixed | Turning on a Skill no longer shows an error when the Skill is already on. |
| `e8e498aee1` (#13547) | Exclude (internal) | — | Outside the App release. |
| `06d98b6300` (#14001) | Exclude (internal) | — | Internal test performance measurement. |
| `59ce02f76b` (#13960) | Exclude (internal) | — | Build and test infrastructure. |
| `d71530344a` (#13999) | Exclude (internal) | — | Test timeout outside the App release. |
| `d553bef1f0` (#13970) | Exclude (internal) | — | Internal event handling change with no documented user-visible improvement. |
| `e4af13b156` (#13959) | Exclude (internal) | — | Test timeout adjustment. |
| `e3afc48fdb` (#13956) | Exclude (internal) | — | Internal setup operations run concurrently, with no documented change to a user-facing action. |
| `4229f0a171` (#13934) | Exclude (internal) | — | Removes redundant accessibility markup without a documented change in behavior. |
| `40d8bdb626` (#13951) | Exclude (internal) | — | Internal title bar refactor. |
| `56afe084c0` (#13943) | Exclude (internal) | — | Grouped with desktop Back and Forward navigation. |
| `12ebd22448` (#13990) | Exclude (internal) | — | Internal test tooling optimization. |
| `e32dda9338` (#13976) | Exclude (internal) | — | Dependency update with no documented user-facing change. |
| `10396a750b` (#13790) | Exclude (internal) | — | Internal search authentication handling with no documented user-visible symptom. |
| `460c875f88` (#13974) | Exclude (internal) | — | Test timing adjustment. |
| `b963e38f46` (#13969) | Exclude (internal) | — | Parallel test execution. |
| `9451932e70` (#13930) | Exclude (internal) | — | Outside the App release. |
| `3b88023307` (#13961) | Exclude (internal) | — | Test timeout adjustment. |
| `129d78ddd5` (#13953) | Exclude (internal) | — | Test label cleanup. |
| `a1f91082f0` (#13952) | Exclude (internal) | — | Test and lint cleanup. |
| `2cd36dfd03` resuming. | Changelog | fixed | The nmem command line now splits large Codex conversation uploads into smaller batches. When you resume an interrupted upload, it checks which batches were already saved. |
| `f8bd537032` (#13957) | Exclude (internal) | — | Staging configuration outside the App release. |
| `abdc9e0f5b` (#13910) | Exclude (internal) | — | Internal code analysis tooling. |
| `feb1f03c2a` (#13908) | Exclude (internal) | — | Excluded from the App release by review. |
| `0807ac6a28` (#13929) | Exclude (internal) | — | Browser test timeout adjustment. |
| `836647f850` (#13963) | Exclude (internal) | — | Internal test performance measurement. |
| `fe6dbac18b` (#13927) | Exclude (internal) | — | Test data size reduction. |
| `03d8867bbc` (#13885) | Highlight + Changelog | added | Use Back and Forward in the desktop header to revisit recent pages. Hover over either button for a short label. |
| `5f3ca2503d` (#13860) | Exclude (internal) | — | Internal engineering log update. |
| `39933c0f5c` (#13857) | Exclude (internal) | — | Development dependency update. |
| `5a807a6292` (#13901) | Exclude (internal) | — | Outside the App release. |
| `6a148419ba` repair. | Highlight + Changelog | fixed | Rebuilding the search index manually now includes the full text of conversation messages, even when Mem hasn't flagged them for repair. |
| `7932e650e7` (#13896) | Exclude (internal) | — | Test connection handling only. |
| `b0a378ac1f` (#13897) | Exclude (internal) | — | Outside the App release. |
| `f677d2378e` subscription. | Changelog | platform | On macOS, you can install a newer stable release when no preview update is available and stay subscribed to preview updates. |
| `825ba4c0c7` (#13858) | Exclude (internal) | — | Browser test timeout adjustment. |
| `4c20c1c5d7` (#13811) | Changelog | added | Processing history now tells you when Mem detects damage to your local search index. |
| `1346c23e91` (#13899) | Exclude (internal) | — | Internal test performance measurement. |
| `a84d5c3b0c` (#13886) | Exclude (internal) | — | Internal test distribution. |
| `d39fa8a2c0` (#12813) | Exclude (internal) | — | Excluded from the App release by review. |
| `86a4e3134b` (#13864) | Exclude (internal) | — | Native test maintenance. |

## Breaking Changes / Migrations

None.
