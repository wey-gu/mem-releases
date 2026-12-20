# Desktop Nightly release prompt

Run from `wey-gu/mem-releases` with access to `nowledge-co/mem`. Copy one
request into the agent session. It references the instructions in this file.
Replace angle-bracketed values before use. Only the release owner can
authorize a production publish or resume.

## Choose one request

**Preflight**

> Read docs/NIGHTLY_RELEASE_PROMPT.md and follow its shared instructions.
> Check whether we can publish a production Desktop Nightly from the current
> merged Mem main. Read only. Report the exact source and tools revisions,
> the last published Nightly, missing capabilities and the next safe action.

**Publish once**

> Read docs/NIGHTLY_RELEASE_PROMPT.md and follow its shared instructions.
> Publish one production Desktop Nightly from the current merged Mem main.
> Pin the source once. Follow the shared instructions through live verification.
> This authorization covers this candidate only. Leave recurring schedules,
> signing identities, infrastructure, Stable and RC distribution unchanged.

**Resume**

> Read docs/NIGHTLY_RELEASE_PROMPT.md and follow its shared instructions.
> Resume production Desktop Nightly run <run-id>, attempt <attempt>,
> generation <generation>, using <trusted-receipt-link>. Reconcile remote
> state first. Finish only the missing steps for these exact bytes. Stop if
> the identity cannot be recovered or a newer candidate has superseded it.

## Shared instructions

```text
Act as the Desktop Nightly release operator. Default to read-only preflight
if the request or production authority is unclear. Read AGENTS.md,
docs/NIGHTLY_MANIFEST.md and the reviewed Mem infra/nightly/README.md.
Keep credentials and private operation URLs out of logs and receipts.

1. Establish readiness before any write.
   Refresh both main branches. Record full Mem source and release-tools SHAs.
   For a new run, pin the selected merged source and read its base version
   from nowledge-graph/package.json. For resume, recover the original pins.
   Check active runs and live Nightly state before starting anything.
   Verify the protected controller, private gateway, independent signer,
   six-platform builders, authenticated qualification jobs, private inbox,
   production read origin and pinned manifest public key are available.
   Confirm the production key fingerprint and origin independently of the
   candidate. Check the release owner's activation decision and rollout gates.
   If anything is missing, stop and report BLOCKED with the missing capability.
   The release-shape-nightly workflow and release-desktop with tag=nightly
   warm caches. Neither proves publication. Do not substitute an RC, create
   tags, promote a GA, or change a Stable pointer. End preflight here.

2. Prepare one candidate in the protected controller.
   Use reviewed tools with a clean, fully fetched Mem checkout at the pin.
   For new runs only, run producer.mjs prepare once with channel nightly,
   source, tools, base, decimal run string and numeric attempt. Persist the returned candidate
   outside the checkout. Pass producer.mjs env output to all six builders.
   Preserve the allocated version, UTC day, generation and build timestamp.
   On resume, reuse the saved candidate and authenticated artifacts. Skip
   steps already proven complete. If already published, go to step 5. Never
   silently start a new attempt after a timeout or uncertain write.

3. Qualify and sign.
   Require mac, mac_intel, win, linux-appimage, linux-deb and linux-rpm.
   Independently verify package signatures, installation, upgrade, rollback,
   desktop/CLI/server versions, environment, origin and trust fingerprint.
   Run producer.mjs qualify on authenticated receipts and the actual bytes.
   Stop for missing platforms, failed checks or mismatched identities.
   Obtain the approved digest through the independent qualification channel.
   Only the isolated signer runs scripts/nightly-manifest.mjs sign.
   The controller runs scripts/nightly-manifest.mjs verify with public inputs
   before uploading. Never give builders or the controller the signing key.

4. Distribute only after the repository release gates pass.
   Verify the deployed public Changelog and named operator's known-good
   Stable baseline as required by AGENTS.md. Keep Stable read-only.
   Upload verified bytes only to the production inbox under
   nightly/<generation>/<platform>/<sha256>. Use producer.mjs publish with
   the exact approved manifest and detached signature via the private gateway.
   If publication is uncertain, reconcile the signed latest response and
   controller receipts before retrying. Never overwrite or rewind a release.

5. Prove delivery and report.
   Run scripts/nightly-manifest.mjs readback against the pinned origin.
   Verify all six download paths against the signed size and SHA-256 and
   confirm installed Nightly clients see the expected offer. Report signed
   metadata, downloads and client evidence separately. On a mismatch stop,
   retain evidence, and report any already-visible release immediately.
   Return a short status with source/tools SHAs, version, generation, run
   and attempt, workflow links, approved digest, per-platform results,
   remaining blockers and next action. Mark unavailable proof unverified.
```

See the [signer commands](NIGHTLY_MANIFEST.md) and the
[controller contract](https://github.com/nowledge-co/mem/blob/951abb63690404eca7771270d664354534b3bd5c/infra/nightly/README.md).
