#!/usr/bin/env bash
set -euo pipefail

if [[ $# != 2 || ! "$2" =~ ^[0-9a-f]{40}$ ]]; then
  echo "Usage: bash resolve-desktop-dependency.sh SOURCE_CHECKOUT RELEASE_SHA" >&2
  exit 2
fi

cd -- "$1"
release_sha="$2"
git cat-file -e "${release_sha}^{commit}"
output="${GITHUB_OUTPUT:-/dev/stdout}"
bundle_script="$(git show "${release_sha}:nowledge-graph/scripts/build-rust-bundle.sh")"

if grep -q -- '--init-desktop-https' <<< "$bundle_script"; then
  entry="$(git ls-tree "$release_sha" hawdb)"
  if [[ -z "$entry" ]]; then
    # nowledge-co/mem#7222: HawDB is a crates.io dependency of the nmem-rs
    # workspace, pinned (version + checksum) in nmem-rs/Cargo.lock, and the
    # build script fetches it itself. Nothing to check out, but the build
    # still needs Python 3.11+ (tomllib) to read that pin.
    lock="$(git show "${release_sha}:nmem-rs/Cargo.lock")"
    registry="$(awk '
      /^\[\[package\]\]/ { name = ""; next }
      /^name = / { name = $3; next }
      /^source = / && name == "\"hawdb\"" { print $3 }
    ' <<< "$lock")"
    if [[ "$registry" == '"registry+https://github.com/rust-lang/crates.io-index"' ]]; then
      echo "mode=registry" >> "$output"
      exit 0
    fi
    # Upstream-main HawDB pins are exact Git revisions (nowledge-co/mem#11689).
    # The build script fetches and verifies the checksummed archive itself;
    # no checkout or registry entry is needed here.
    if [[ "$registry" =~ ^\"git\+https://github\.com/nowledge-co/hawdb\.git\?rev=([0-9a-f]{40})#([0-9a-f]{40})\"$ ]] && \
       [[ "${BASH_REMATCH[1]}" == "${BASH_REMATCH[2]}" ]]; then
      echo "mode=archive" >> "$output"
      echo "hawdb_rev=${BASH_REMATCH[1]}" >> "$output"
      exit 0
    fi
    echo "::error::Source must pin HawDB as one crates.io package or an exact Git revision in nmem-rs/Cargo.lock (or, before #7222, as an exact dependency gitlink)." >&2
    exit 1
  fi
  read -r entry_mode kind sha dependency_path <<< "$entry"
  if ! [[ "$entry_mode" == 160000 && "$kind" == commit && "$sha" =~ ^[0-9a-f]{40}$ && "$dependency_path" == hawdb ]]; then
    echo "::error::Source must record HawDB as an exact dependency gitlink." >&2
    exit 1
  fi
  {
    echo "mode=gitlink"
    echo "sha=$sha"
  } >> "$output"
fi
