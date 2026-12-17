#!/usr/bin/env node
import { readFile, writeFile } from 'node:fs/promises';
import { parseArgs } from 'node:util';

const PUBLIC_ERROR_CODES = new Set([
  'method_not_allowed', 'operator_expired', 'operator_denied', 'operator_upstream_redirect',
  'operator_identity_mismatch', 'operator_gateway_unavailable',
  'operator_request_invalid', 'operator_credential_store_unavailable',
  'operator_upstream_transport_failed', 'operator_upstream_response_invalid',
  'desktop_update_protocol_unsupported', 'desktop_update_request_invalid',
  'desktop_update_operator_denied', 'desktop_update_control_unavailable',
  'desktop_update_revision_conflict', 'desktop_update_operation_conflict',
  'desktop_update_transition_invalid', 'desktop_update_artifact_unready',
  'desktop_update_identity_conflict', 'desktop_update_preview_denied', 'desktop_update_preview_target_changed',
]);

const { values } = parseArgs({
  options: {
    input: { type: 'string' },
    output: { type: 'string' },
  },
});

const TRANSPORT_CODES = new Set([
  'ENOTFOUND', 'EAI_AGAIN', 'ECONNREFUSED', 'ECONNRESET', 'ETIMEDOUT',
  'UND_ERR_CONNECT_TIMEOUT', 'UND_ERR_HEADERS_TIMEOUT', 'UND_ERR_BODY_TIMEOUT', 'UND_ERR_SOCKET',
]);

let stage = 'operator_request';
let httpStatus;
try {
  if (!values.output) throw new Error('--output is required');
  const url = process.env.DESKTOP_UPDATE_OPERATOR_URL;
  const nonce = process.env.DESKTOP_UPDATE_INVOCATION_NONCE;
  if (!url || !nonce) throw new Error('Operator URL and invocation nonce are required');
  const request = values.input
    ? JSON.parse(await readFile(values.input, 'utf8'))
    : { action: 'status' };
  stage = 'runner_to_operator_transport';
  const response = await fetch(url, {
    method: 'POST',
    redirect: 'manual',
    signal: AbortSignal.timeout(30_000),
    headers: {
      'Content-Type': 'application/json',
      'X-Invocation-Nonce': nonce,
    },
    body: JSON.stringify(request),
  });
  httpStatus = response.status;
  if (httpStatus >= 300 && httpStatus < 400) {
    console.error(JSON.stringify({ ok: false, stage: 'runner_to_operator_response',
      http_status: httpStatus, error_code: 'operator_redirect' }));
    process.exit(1);
  }
  stage = 'runner_to_operator_response';
  const result = await response.json();
  stage = 'operator_receipt_write';
  await writeFile(values.output, `${JSON.stringify(result, null, 2)}\n`, { mode: 0o600 });
  const summary = { ok: response.ok, http_status: response.status };
  if (response.ok && result && Number.isSafeInteger(result.revision)) summary.revision = result.revision;
  if (response.ok && ['uninitialized', 'stable', 'completed', 'draft', 'published', 'held', 'stopped', 'recovered'].includes(result?.mode)) {
    summary.mode = result.mode;
  }
  const stableVersion = result?.stable?.version ?? result?.stable_version;
  if (response.ok && typeof stableVersion === 'string' && /^\d+\.\d+\.\d+$/.test(stableVersion)) {
    summary.stable_version = stableVersion;
  }
  const candidateVersion = result?.candidate?.version ?? result?.candidate_version;
  if (response.ok && typeof candidateVersion === 'string' && /^\d+\.\d+\.\d+$/.test(candidateVersion)) {
    summary.candidate_version = candidateVersion;
  }
  if (!response.ok && PUBLIC_ERROR_CODES.has(result?.error_code)) {
    summary.error_code = result.error_code;
    if (['operator_upstream_redirect', 'operator_upstream_response_invalid'].includes(result.error_code)
        && Number.isInteger(result.upstream_http_status)
        && result.upstream_http_status >= 100 && result.upstream_http_status <= 599) {
      summary.upstream_http_status = result.upstream_http_status;
    }
  }
  console.log(JSON.stringify(summary));
  if (!response.ok) process.exitCode = 1;
} catch (error) {
  const transportCode = error?.cause?.code;
  const errorCode = stage === 'runner_to_operator_transport'
    ? error?.name === 'TimeoutError' ? 'operator_timeout'
      : TRANSPORT_CODES.has(transportCode) ? transportCode : 'operator_transport_failed'
    : stage === 'runner_to_operator_response' ? 'operator_response_invalid'
      : stage === 'operator_receipt_write' ? 'operator_receipt_write_failed' : 'operator_request_invalid';
  console.error(JSON.stringify({ ok: false, stage, http_status: httpStatus, error_code: errorCode }));
  process.exitCode = 1;
}
