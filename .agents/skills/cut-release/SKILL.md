---
name: cut-release
description: >-
  Prepare, cut, resume, promote and verify Nowledge Mem App release candidates
  and GA releases in mem-releases. Use for requested RC/GA release operations,
  fixed-source qualification and delivery checks. Use write-release-notes for
  copy-only requests; Cloud service deployment is outside this skill.
---

# Cut Nowledge Mem releases

## Read the owning procedure

Read [AGENTS.md](../../../AGENTS.md) and [RELEASE_SOP.md](../../../RELEASE_SOP.md)
before acting. They own release ordering, exact-source admission and delivery
requirements. Inspect the selected workflow's current inputs before dispatch;
do not replay commands from a previous release as authority.

For copy and website entries, use
[write-release-notes](../write-release-notes/SKILL.md). For a new reviewed helper
plan, read [the release driver](../../../docs/release-driver.md). Use the
surface-specific references below only for channels in scope.

## Establish intent and existing state

Resolve the requested version, RC number or accepted RC for GA, channels and
whether this is preparation or publication. Inspect existing release records,
tags, draft/public Releases, workflow runs and delivery receipts first. Do not
start a second build or publication while the original action is pending or
its outcome is uncertain.

An inspection, documentation or preparation-only request is not publication
authorization. Perform the requested checks and non-publishing preparation;
create tags, distribute packages and send announcements only within the user's
authorized scope. Retain required independent review and owner-controlled
operations without asking again for actions already authorized.

Record the exact source SHA, previous published GA, reviewed tooling identity,
original producer run/attempt, artifact hashes and operation UUIDs as they
become known. Distinguish artifact producer identity from the tooling used to
promote it. Read current facts rather than treating an old worksheet as proof.

## Prepare and qualify the source

1. Follow SOP sections 1-2: merge a version-only PR if needed, independently
   of website notes, then select an already-merged main commit with the intended
   version. Freeze it as both `RELEASE_BASE_SHA` and `RELEASE_SHA`. Do not merge
   moving main into the fixed release branch or rewrite an existing tag.
   Reviewed release repairs and legacy replay candidates follow the SOP's
   separate provenance rules and require a new RC where specified.
2. Audit the complete previous-published-GA to `RELEASE_SHA` range. Use the notes
   skill for the canonical website entry and fixed-source OpenAPI receipt.
   Request mirror synchronization through its owner; verify deployment and
   public Changelog readback before package distribution. Source qualification
   can proceed independently while website work is pending.
3. Complete source preflight and require terminal success for both
   `ci/mem-frontend-e2e` and `ci/mem-shell-e2e` on the exact `RELEASE_SHA` before
   any RC/GA tag or package distribution. Missing, skipped, pending, failed or
   different-SHA results do not qualify it. Follow SOP section 4 for controlled
   exact-SHA CI. Do not inspect, wait for, trigger or gate on the independent
   ARM64 native-link postsubmit.

## Cut and accept an RC

Follow SOP section 5 and the selected official workflow definitions. Verify
coordinated tags resolve to the accepted source; retain workflow run and
attempt identity. Check existing runs before dispatching another one. Keep
RCs off GA/latest delivery routes.
If a tag-triggered workflow distributes RC packages, require the website
deployment and public readback before creating its trigger tag.
If mobile is in scope, retain its original signed build-only run for later
promotion, following the SOP's publication/distribution flag contract.

After building, install or extract the exact artifacts and execute their App,
embedded server and installed CLI surfaces where applicable. Require the
expected version and reject empty, zero or placeholder versions; installation,
startup, readiness and parsing failures fail the gate. Bind results to artifact
hashes. A source manifest, archive listing or workflow success alone is not
packaged runtime acceptance.

Read [Desktop version acceptance](../../../docs/DESKTOP_VERSION_E2E.md) for
Desktop and [Docker version acceptance](../../../docs/DOCKER_VERSION_E2E.md)
for Docker. Use native runner evidence when a platform cannot run locally.

## Promote accepted bytes to GA

Follow SOP section 6. Promote the accepted RC's original artifact bytes without
rebuilding. Confirm the website prerequisite before dispatch: R2 uploads can
become public before a workflow finishes, even while GitHub remains a draft.
Reconcile partial publication by original run, UUID and hash instead of starting
a fresh attempt or treating a failed publisher as successful.

Enumerate the core and configured optional delivery lanes from the request,
SOP and workflows. Verify each lane separately, including CLI/PyPI, Docker,
APT, Desktop and mobile when in scope. Keep deferred RPM, Vulkan and CUDA
status explicit; use [deferred CUDA guidance](../../../docs/DEFERRED_CUDA_RELEASE.md)
when applicable. A missing or pending artifact is not a successful delivery.

For an App GA, include SOP section 6.3's mobile distribution step unless the
user explicitly scopes it out. Read [mobile RC promotion](../../../MOBILE_RC_PROMOTION.md):
reuse the original successful signed producer, including its tooling SHA.
Use SOP section 6.3 and current workflow inputs for `publish`/`distribute`
defaults; for verification-only dispatch, explicitly set both to `false`.
Verify TestFlight external-group distribution and report Beta App Review status
separately; verify public Android APK bytes and its latest route. Upload alone
does not prove distribution.

For Desktop, retain the named operator, observed authority revision, persisted
operation UUID and stable recovery baseline. Follow the SOP's exact-candidate
prepare/publish sequence. Verify native update-control responses on all six
platforms using the previous version's User-Agent and fresh request IDs: expected
version, target, URL, size, SHA-256 and `no-store`. Ordinary `/latest` or
`/update.json` is insufficient. Only then perform the authority's audited
`complete` operation. Do not deploy Backbone merely to set a release version.

## Resume and close out

For an interrupted release, inspect remote outcomes and original receipts before
another write. Keep sealed evidence and existing producer lineage. Never delete
driver state, rewrite a tag, rerun an uncertain action or rebuild under an
existing identity to manufacture completion. The driver is for new reviewed
plans; existing operations keep their supported recovery path.

After GA publication, use the notes skill and SOP section 7 to date only the
canonical website entry with the actual GA UTC day. Verify deployment and both
the public Changelog and argument-less release-notes feed. Do not merge the
release branch back or add release-only metadata to Mem.

Keep source/CI, website, build/artifact, public delivery, Desktop authority and
mobile acceptance receipts in `release-records/<version>/`. Report the exact
version, source, accepted RC, channel outcomes and remaining owner-controlled
or deferred steps. Draft announcements from verified outcomes; sending one
requires the user's explicit request and the service's supported skill/tools.
