# Nightly manifest signing

This tool covers the independent signer and public verification steps of the
[Mem controller contract](https://github.com/nowledge-co/mem/blob/951abb63690404eca7771270d664354534b3bd5c/infra/nightly/README.md).
It does not grant release authority or turn the cache-warming build into a publisher.

Use Node 22 in a reviewed, pinned release-tools checkout. Independently pin
`NMEM_NIGHTLY_ENVIRONMENT` (staging or production), `NMEM_NIGHTLY_ORIGIN`
(canonical HTTPS origin) and `NMEM_NIGHTLY_KEY` (standard base64 of the raw
32-byte manifest public key). Use separate signing identities per environment.

Require an authenticated independent qualification job to check all six actual
packages and installed receipts with `producer.mjs qualify`. That job must
approve the lowercase SHA-256 of the exact compact UTF-8 output excluding the
final newline. Transport this digest as `NMEM_APPROVED_MANIFEST_SHA256` via
the protected approval channel. Never accept it from the build or calculate
it from the untrusted file at signing time. A matching digest cannot establish
who approved it.

Only the isolated signer receives `NMEM_NIGHTLY_SIGNING_KEY_FILE`, a
protected file containing the Ed25519 PKCS#8 PEM. Do not run candidate code
or expose producer credentials in this job. Pass only the detached signature
and manifest to the controller. Stop on any nonzero exit.

```sh
node scripts/nightly-manifest.mjs sign manifest.json > signature.base64
```

In the protected controller, verify before uploading or staging any objects.
Keep its separate request signing key out of the signer. Follow the controller
contract for inbox uploads and private publication after release gates pass.

```sh
node scripts/nightly-manifest.mjs verify manifest.json signature.base64
```

After publication, use the same independently pinned public settings and
approved digest to verify a fresh response. A mismatch blocks acceptance.
Preserve the counter and artifacts for recovery. This check covers the signed
metadata only. Verify actual downloads and installed upgrades separately.

```sh
node scripts/nightly-manifest.mjs readback manifest.json
```
