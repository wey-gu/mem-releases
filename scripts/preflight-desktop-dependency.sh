#!/usr/bin/env bash
set -euo pipefail

usage() {
  echo "Usage: bash scripts/preflight-desktop-dependency.sh SOURCE_CHECKOUT TOOLS_SHA_OR_TAG RELEASE_SHA" >&2
  exit 2
}

if [[ $# != 3 || ! "$3" =~ ^[0-9a-f]{40}$ ]]; then
  usage
fi

source_checkout="$1"
case "$2" in
  release-tools/*) tools_ref="refs/tags/$2" ;;
  refs/tags/release-tools/* | refs/tags/v*-*) tools_ref="$2" ;;
  *)
    [[ "$2" =~ ^[0-9a-f]{40}$ ]] || usage
    tools_ref="$2"
    ;;
esac
release_sha="$3"
tools_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
resolver_path=scripts/resolve-desktop-dependency.sh
tools_sha="$(git -C "$tools_dir" rev-parse --verify "${tools_ref}^{commit}")"
resolver="$(mktemp)"
trap 'rm -f -- "$resolver"' EXIT

check_resolver() {
  git -C "$tools_dir" show "$1:$resolver_path" > "$resolver" &&
    (unset GITHUB_OUTPUT; exec bash "$resolver" "$source_checkout" "$release_sha")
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
