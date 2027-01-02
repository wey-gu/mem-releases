#!/usr/bin/env bash
# Compile only. No installer, release credentials, native pairing or publication.
set -euo pipefail
root=$PWD
status="$root/integrations/hawdb/workspace_status.sh"
suffix=
if [[ "$RUNNER_OS" == Windows ]]; then
  export MSYS2_ARG_CONV_EXCL='//;@nmem_server_src//'
  suffix=.exe
fi

build_one() (
  local target=$1 binary=$2 profile=release output
  if [[ $binary == nmem-server ]]; then
    cd integrations/hawdb
    if [[ $RUNNER_OS == macOS ]]; then profile=release-macos-server; fi
  fi
  local args=(--config="$profile" --remote_cache= --workspace_status_command="$status")
  if [[ $RUNNER_OS == macOS && $binary != desktop-shell ]]; then
    args+=(--macos_minimum_os=12.0)
  fi
  # Cargo build scripts use Bazel's action environment. Point CMake at
  # Ninja without forwarding the entire runner PATH.
  if [[ $RUNNER_OS == Windows && ( $binary == nmem-legacy-graph-reader || $binary == nmem-server ) ]]; then
    local ninja ninja_dir
    ninja=$(command -v ninja.exe) || { echo "Missing ninja.exe on runner PATH" >&2; exit 1; }
    ninja_dir=$(cygpath -am "$(dirname "$ninja")") || exit 1
    args+=("--action_env=CMAKE_PROGRAM_PATH=$ninja_dir")
  fi
  bazel build "${args[@]}" "$target" || exit 1
  output=$(bazel cquery "${args[@]}" --output=files "$target" | tr -d '\r' |
    awk -F/ -v name="$binary$suffix" '$NF==name {print}') || exit 1
  [[ -n $output && -s $output && -x $output ]] || {
    echo "No unique executable for $target: $output" >&2
    exit 1
  }
  file "$output" || exit 1
  openssl dgst -sha256 "$output" || exit 1
)

case "${PROBE_BINARY:-}" in
  ""|desktop-shell|nmem|browse-now|nmem-legacy-graph-reader|nmem-server) ;;
  *) exit 2 ;;
esac
# Sample only compiler counters, not command lines or environment variables.
monitor_server() {
  local sleeper=""
  trap 'kill "$sleeper" 2>/dev/null || true; exit 0' TERM
  while true; do
    date -u
    df -Pk . | tail -1
    if [[ $RUNNER_OS == macOS ]]; then
      sysctl vm.swapusage
      vm_stat | grep -E 'Pages free|Pages occupied by compressor|Swapins|Swapouts'
    else
      grep -E '^(MemAvailable|SwapFree):' /proc/meminfo
    fi
    ps -Ao pid=,pcpu=,rss=,time=,comm= |
      awk '$NF ~ /(^|\/)rustc$/ {print "rustc pid=" $1, "cpu%=" $2, "rss_KiB=" $3, "cpu_time=" $4}'
    sleep 60 &
    sleeper=$!
    wait "$sleeper"
  done
}

failed=0
probe() {
  if [[ -n ${PROBE_BINARY:-} && $2 != "$PROBE_BINARY" ]]; then return 0; fi
  echo "::group::$2"
  if build_one "$1" "$2"; then
    echo "- PASS $2" >> "$GITHUB_STEP_SUMMARY"
  else
    echo "- FAIL $2" >> "$GITHUB_STEP_SUMMARY"
    failed=1
  fi
  echo "::endgroup::"
}
probe //nowledge-graph/desktop-shell:desktop-shell desktop-shell
probe //nmem-rs/crates/nmem-cli:nmem_cli_bin nmem
probe //nmem-rs/crates/nmem-browse:browse_now_bin browse-now
probe //tools/nmem-legacy-reader/reader:nmem-legacy-graph-reader nmem-legacy-graph-reader
if [[ ${SERVER_ONLY:-false} == true ]]; then
  [[ ${PROBE_BINARY:-} == nmem-server ]] || exit 2
  (set +e; monitor_server) &
  monitor_pid=$!
  trap 'kill "$monitor_pid" 2>/dev/null || true; wait "$monitor_pid" || true' EXIT
elif [[ -z ${PROBE_BINARY:-} || $PROBE_BINARY == nmem-server ]]; then
  bazel shutdown
fi
probe @nmem_server_src//:nmem_server_hawdb_nightly_bin nmem-server
exit "$failed"
