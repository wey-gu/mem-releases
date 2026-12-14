# Packaged Desktop version acceptance

A successful `release-desktop` run triggered by a canonical RC tag in this
repository automatically starts `desktop-version-e2e.yml` on `main`. Once the
six exact package receipts pass, the publisher verifies the uploaded GitHub
assets against them and publishes the existing draft as a GitHub Pre-release.
Only the GitHub Pre-release is made public. The stable Desktop feed, APT, and
GA promotion continue through their existing workflows. Opted-in Macs can
then discover the RC.

For a held release, use a manual, immutable tagged Desktop build and manually
run `desktop-version-e2e.yml` with the exact completed build run ID, source tag,
and full Mem `RELEASE_SHA`. The manual verification path keeps the release in
its current state. Retain the verification run URL and workflow SHA alongside
the release record.

The workflow downloads the original artifacts from that run and requires all
six packaging paths: ARM DMG, Intel DMG, NSIS, DEB, AppImage, and RPM. It copies
the complete signed App from each DMG, installs original NSIS/DEB/RPM packages,
and uses AppImage's extracted AppRun with its original APPIMAGE/APPDIR identity.
RPM executes as an unprivileged user on Fedora; each other case uses a fresh
native hosted runner. Do not run the verifier against a developer profile.

The build run must identify that exact RC tag, including its suffix. Manual builds must use the canonical release tag or an approved immutable
release-tools repair tag. Repository-dispatch builds are rejected.
Receipts also bind the build workflow commit, attempt and immutable artifact ID;
another RC built from the same source version and SHA cannot qualify this one.

Each case executes the real App's standalone `--version`, then the bundled
server's `--version`, then starts the original App normally and waits for its
owned backend and normal CLI installation. App/server/installed `nmem` versions
must equal the numeric source version; the App's updater platform must match
the packaging path. The server's build marker and live `/health/details` SHA
must equal `RELEASE_SHA`. If the verified release source declares RC stamp
support, the original App must also report the candidate's full tag version
through `--build-release-version`. This value is bound in every platform
receipt. Historical source without the stamp retains the numeric version
check. `browse-now` retains its independent component version.

### Legacy private pilot publication

The public RC channel uses GitHub Pre-releases. For a separately authorized
private pilot, use the audited `desktop-update-control` action `preview_publish` on main.
Before provisioning its credentials, configure and verify the dedicated
`desktop-preview-publish` GitHub environment with a main-only branch policy
and the required production reviewers. Pass `verification_run_id` as a JSON
string, the full RC `version`, and `source_sha` in `preview_operation`.
Use the exact observed authority revision for the mutation.

After the environment approves the job, it requires a successful
`desktop-version-e2e` acceptance on main. It downloads both original Mac
artifacts by ID and checks their build attempt, workflow SHA and package
digests against their installed-version receipts. In that same job it copies
the installers to the private R2 bucket, reads back their sizes and hashes,
and submits the locally generated manifest. The upload refuses to replace
existing objects with different bytes. The job compares the complete manifest
with authority readback. Full preview status and operator receipts stay out
of public job logs and artifacts. The authority keeps the operation audit.

Use `preview_withdraw` to retire
the offer or `preview_revoke` to revoke the active enrollment. Both GA promotion
workflows record the exact source RC in the draft release. The prepare action
uses that record to verify the source commit and both macOS installers, including
when the RC was never offered on the internal channel. For an older draft
without the record, provide the verified source RC as `promoted_from` in the
prepare action's preview JSON. If the RC was registered, the authority also
checks its private release record.
Detailed backend status, database connection and services must all be ready.
CLI discovery observes a fresh login/Windows registry PATH; the verifier never
adds a missing wrapper directory to make installation appear successful.
The selected entry's parent must resolve to an existing approved installation
directory, including directory aliases such as Fedora's
[`/usr/local/sbin -> bin`](https://fedoraproject.org/wiki/Changes/Unify_bin_and_sbin).
Preserve and execute the selected path. Resolve only its parent: package-owned
leaf links may target a resource payload, while an entry in a foreign directory
must fail even when its leaf link targets an installed wrapper. A missing
per-user installation directory must not prevent a system-installed CLI from
passing. `InstalledCliDirectoryContract` protects these filesystem boundaries.
Windows also reads the NSIS uninstall registration for that exact App path and
requires its DisplayVersion, product name and executable identity to agree.

Any install, launch, timeout, nonzero exit, malformed response, wrong identity,
or absent CLI fails acceptance. Successful receipts include package SHA-256,
build run ID, source SHA, actual execution paths, and observed outputs. The
aggregate job requires six distinct successful receipts for the same candidate.
Parser/aggregate contract tests are not native artifact proof.

The RC is not qualified while the workflow is pending or failed. Preserve its
failure logs, repair the responsible source/tooling boundary, rebuild changed
artifacts, and rerun against the exact resulting build. Source preflights, the
pre-tag frontend/shell E2E gates, Changelog deployment/readback, and owner smoke
remain separate release requirements.
