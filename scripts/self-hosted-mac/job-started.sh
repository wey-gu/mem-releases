#!/bin/bash
# Runner job-started hook (ACTIONS_RUNNER_HOOK_JOB_STARTED) for mac-mini-m4.
# Builds can leave read-only trees in the reused workspace (Bazel outputs, a
# copied dSYM: nowledge-co/mem#14981). actions/checkout then fails with
# EACCES. This runs before every job, independent of the workflow version an
# old rc tag pins. The runner runs hooks with bash -e, so every command must
# tolerate failure (missing paths, files it cannot change): it must never
# fail the job.
#
# Install on the runner: copy to ~/actions-runner/hooks/job-started.sh, add
# ACTIONS_RUNNER_HOOK_JOB_STARTED=<that path> to ~/actions-runner/.env, and
# restart the runner service.
set +e
W="${NMEM_RUNNER_WORK:-/Users/ghrunner/actions-runner/_work}"
for d in "$W/mem-releases" "$W/_temp"; do
  [ -e "$d" ] && chmod -R u+w "$d" 2>/dev/null || true
done
find "${TMPDIR:-/tmp}" -maxdepth 1 -name "nmem-release-smoke.*" -mmin +60 \
  -exec chmod -R u+w {} + -exec rm -rf {} + 2>/dev/null || true
exit 0
