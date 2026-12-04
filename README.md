# mem-releases

Release artifacts for Nowledge Mem.

Agent entrypoints:

- [AGENTS.md](AGENTS.md): release ordering, source identity and acceptance gates.
- [cut-release](.agents/skills/cut-release/SKILL.md): App RC/GA execution and resumption.
- [write-release-notes](.agents/skills/write-release-notes/SKILL.md): release-note authoring and validation.

See [RELEASE_SOP.md](RELEASE_SOP.md) for the fixed-SHA release procedure and
[docs/RELEASE_NOTES_GUIDE.md](docs/RELEASE_NOTES_GUIDE.md) for the release notes
and changelog standard.

Use the [resumable local release driver](docs/release-driver.md) to prepare,
run and inspect a reviewed helper plan from one location, without repeating
successful or uncertain release actions.
