# Opt-in Nightly Desktop Engineering Artifacts

Ordinary `release-desktop.yml` nightly runs (`tag=nightly`, dispatched daily and
on dependency changes by `release-shape-nightly.yml`) warm caches and verify
packaging without uploading installers.

When an engineer needs downloadable installers from a pinned `nowledge-co/mem`
commit without cutting an RC tag or mutating any release surface, dispatch
`release-desktop.yml` manually with `retain_nightly_artifacts=true`:

```sh
gh workflow run release-desktop.yml -R wey-gu/mem-releases --ref main \
  -f tag=nightly \
  -f source_ref=<branch-or-40-hex-sha> \
  -f publish=false \
  -f retain_nightly_artifacts=true
```

## Boundaries and Guarantees

- **Strict admission**: `retain_nightly_artifacts=true` is accepted only for
  `workflow_dispatch` with `tag=nightly`, `publish=false`, and both Windows
  probe/benchmark inputs off. Any other combination fails closed in `meta`.
- **RC and GA paths unchanged**: `is_dry_run=false`, `run_publish=false`, and
  `run_vulkan=false` remain enforced, so `prerelease-*`, `publish`, R2, APT,
  the auto-updater feed, and GitHub Releases remain unreachable. Existing RC
  (`v*-rc*`) and GA (`v*`) workflows are untouched.
- **Dedicated artifact buckets**: Packages are uploaded under 7-day
  `nightly-desktop-<platform>-<sha12>` workflow artifacts (never the standard
  `macos-arm64` / `macos-x86_64` / `windows-x86_64` / `linux-deb-appimage` /
  `linux-rpm` RC/GA buckets), alongside a safe JSON provenance receipt
  (`nightly-provenance-<platform>.json`) containing SHA-256 digests, byte
  sizes, pinned `source_sha`, `tools_sha`, and `published: false`.
- **Fail-closed smoke**: On macOS arm64 and Linux deb/AppImage, missing
  `scripts/release-smoke-core.sh` fails the job instead of skipping smoke.
- **Shared tracker isolation**: Runs with `retain_nightly_artifacts=true` do
  not modify the shared `Nightly release-shape build is failing` issue.
- **Not a distribution channel**: Engineering artifacts are unreleased and
  cannot be promoted to RC/GA or served via the Nightly update authority.
