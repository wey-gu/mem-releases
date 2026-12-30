# Desktop Nightly Channel Activation Checklist

`.github/workflows/release-nightly.yml` implements the isolated Desktop Nightly
producer, six-platform build, independent qualification, isolated signing, R2
inbox upload, private controller publish, and signed readback pipeline without
touching existing RC (`v*-rc*`), GA (`v*`), `release-desktop.yml`, Stable R2,
APT, or Stable updater workflows.

Live Nightly publication remains intentionally gated until an operator completes
the environment, key, and Cloudflare ingress setup below.

## 1. Prerequisites already bootstrapped (nowledge-co/mem#14330)

- Dedicated Cloudflare D1 databases (`nmem-nightly-staging`,
  `nmem-nightly-production`), R2 inbox/serving buckets, and `producer`/`read`
  Workers have already been provisioned in private bootstrap state (ingress and
  keys held closed).
- `nowledge-co/mem` `main` carries `infra/nightly/producer.mjs`,
  `nmem-rs/release_build.rs`, and `nowledge-graph/src-tauri/src/desktop_nightly.rs`.

## 2. Source prerequisite before first live publish

`scripts/qualify_nightly_package.py` follows `infra/nightly/README.md` step 3:
it **refuses to copy** `environment`, `origin`, or `keySha256` from candidate
inputs. Before a live qualification run can pass, `nowledge-co/mem` must expose
an independently observable compiled Nightly config probe on the installed
Desktop binary (`--nightly-update-config` JSON output or `/health/details`
`nightly` object reporting compiled `environment`, `origin`, and `key`).

## 3. Protected GitHub Environments (`wey-gu/mem-releases`)

Create four separate GitHub Environments with **distinct** Ed25519 key pairs
for staging vs production and **distinct** producer vs manifest signing keys:

1. `nightly-staging-controller`
   - Variables: `NMEM_NIGHTLY_ORIGIN` (canonical `https://...` without trailing slash),
     `NMEM_NIGHTLY_KEY` (standard base64 raw 32-byte Ed25519 manifest public key)
   - Secrets: `NMEM_CONTROL_URL` (authenticated gateway URL ending in /control),
     `NMEM_PRODUCER_KEY_PEM` (Ed25519 PKCS#8 PEM for producer request auth)
2. `nightly-staging-signer` (recommended: require human reviewer approval)
   - Variables: `NMEM_NIGHTLY_ORIGIN`, `NMEM_NIGHTLY_KEY`
   - Secrets: `NMEM_NIGHTLY_SIGNING_KEY_PEM` (Ed25519 PKCS#8 PEM matching `NMEM_NIGHTLY_KEY`)
3. `nightly-production-controller` (separate keys, origin, and inbox bucket from staging)
4. `nightly-production-signer` (required reviewers; separate manifest signing key from staging)

### Restricted inbox

Keep the producer private with no routes, previews or workers.dev. Deploy
`infra/nightly/private-producer.mjs` next to the reviewed Mem
`infra/nightly/authority.mjs` with its existing DB, INBOX, BUCKET and ENVIRONMENT.
Only the public verification keys are bound from Secrets Store as PRODUCER_KEY
and PUBLIC_KEY. Keep the signer and producer private keys in their respective
protected environments.

Deploy `infra/nightly/gateway.mjs` on a separate HTTPS hostname. Bind PRODUCER
as a service, INBOX as the isolated upload bucket, LIMIT as a rate limiter,
the same verification keys, ENVIRONMENT and ORIGIN. Do not bind DB or BUCKET.
Only signed, fresh controller envelopes reach /control. The /inbox endpoint
requires both signatures, scopes reads and writes to the manifest and uses
16 MiB parts. Completion verifies SHA-256 before conditional creation. The
client reads the whole inbox object back before requesting staging.
On rollback disable gateway ingress first and preserve all counters and data.

## 4. Cloudflare Worker activation (staging first, then explicit production GO)

Following `nowledge-co/mem/infra/nightly/STAGING.md` and `PRODUCTION.md`:

1. Bind `PRODUCER_KEY` and `PUBLIC_KEY` (via Cloudflare Secrets Store using
   `nmem_nightly__staging__<purpose>__v<gen>`) and attach isolated staging
   custom domain / private producer gateway route (never under the Stable origin).
2. Run a manual staging dispatch:
   ```sh
   gh workflow run release-nightly.yml -R wey-gu/mem-releases --ref main \
     -f environment=staging -f source_ref=main -f publish=true
   ```
3. Verify `/latest?request_id=<uuid>`, all six platform downloads, and an
   installed Nightly client upgrade on staging.
4. Only after staging proof and explicit release-owner production GO, configure
   production keys/ingress and run `environment=production`.

## 5. Recurring production releases

The default branch starts a production release from Mem main at 00:00 and
12:00 Asia/Shanghai daily (16:00 and 04:00 UTC). These are trigger times.
GitHub queueing, builds, qualification and signer approval can delay publication.
Scheduled runs share the manual production concurrency group and require the
same protected environments and activation steps above. Missing controller
configuration fails preparation. Manual runs still default to staging with
publication disabled. The hourly release-shape cache warmer is independent.
