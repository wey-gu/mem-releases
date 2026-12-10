#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 3 || "$2" != release-tools/* || ! "$3" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: bash scripts/preflight-desktop-dependency.sh SOURCE_CHECKOUT release-tools/TAG RELEASE_SHA" >&2
  exit 2
fi

source_checkout="$1"
tools_ref="refs/tags/$2"
release_sha="$3"
tools_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
resolver_path=scripts/resolve-desktop-dependency.sh
tools_sha="$(git -C "$tools_dir" rev-parse --verify "${tools_ref}^{commit}")"
resolver="$(mktemp)"
trap 'rm -f -- "$resolver"' EXIT

check_resolver() {
  git -C "$tools_dir" show "$1:$resolver_path" > "$resolver" &&
    bash "$resolver" "$source_checkout" "$release_sha"
}

echo "Checking source $release_sha with $tools_ref ($tools_sha)" >&2
if check_resolver "$tools_sha"; then
  exit 0
fi

echo "Release tools $tools_sha did not pass dependency resolution for $release_sha." >&2
if main_sha="$(git -C "$tools_dir" rev-parse --verify 'refs/remotes/origin/main^{commit}')" &&
   [[ "$main_sha" != "$tools_sha" ]] &&
   check_resolver "$main_sha" >/dev/null 2>&1; then
  echo "Tools commit $main_sha accepts this source. Review it before selecting a new release-tools tag." >&2
fi
exit 1
