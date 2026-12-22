#!/usr/bin/env python3
"""Publish a GitHub RC only when its assets match the Desktop acceptance output."""

import json
import os
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from desktop_version_receipts import accept, validate_build_identity

from verify_packaged_desktop import PLATFORMS, require


RC_TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-rc[1-9][0-9]*")


def verify_release(tag, release, expected):
    require(release["tagName"] == tag and release["isPrerelease"] is True, "Unexpected GitHub release identity")
    require(type(release["isDraft"]) is bool, "Missing GitHub draft state")
    actual = {}
    for asset in release["assets"]:
        name = asset["name"]
        require(name not in actual and asset["state"] == "uploaded" and asset["size"] > 0,
                f"Incomplete or duplicate GitHub asset: {name}")
        actual[name] = asset["digest"]
    require(actual == expected, "GitHub assets differ from the accepted Desktop packages")


def run_gh(args):
    return subprocess.check_output(["gh", *args], text=True, timeout=45)


def publish(repo, tag, expected, tools_sha, gh=run_gh):
    require(RC_TAG.fullmatch(tag), "Publication requires a canonical RC tag")
    require(len(expected) == len(PLATFORMS), "Publication requires all six accepted packages")
    view = ["release", "view", tag, "--repo", repo, "--json", "databaseId,tagName,isDraft,isPrerelease,assets"]
    release = json.loads(gh(view))
    verify_release(tag, release, expected)
    if release["isDraft"]:
        gh(["api", "--method", "PATCH", f"repos/{repo}/releases/{release['databaseId']}",
            "-F", "draft=false", "-F", "prerelease=true", "-f", "make_latest=false",
            "-f", f"target_commitish={tools_sha}"])
        release = json.loads(gh(view))
        verify_release(tag, release, expected)
    require(release["isDraft"] is False, "GitHub RC is still a draft after publication")


def validate_verifier(repo, run, tag):
    require(run["event"] == "workflow_dispatch" and run["path"] == ".github/workflows/desktop-version-e2e.yml"
            and run["head_repository"]["full_name"] == repo and run["status"] == "completed"
            and run["conclusion"] == "success", "Expected successful Desktop version acceptance")
    require(run["head_branch"] in ("main", tag) or
            re.fullmatch(re.escape(f"release-tools/{tag[1:]}-r") + r"[1-9][0-9]*", run["head_branch"]),
            "Unexpected verification ref")


def qualify(repo, tag, verification_id):
    require(RC_TAG.fullmatch(tag) and re.fullmatch("[1-9][0-9]*", verification_id), "Invalid RC or run ID")

    def api(path):
        return json.loads(run_gh(["api", f"repos/{repo}/{path}"]))

    verifier = api(f"actions/runs/{verification_id}")
    validate_verifier(repo, verifier, tag)
    require(api(f"compare/{verifier['head_sha']}...main")["behind_by"] == 0, "Unmerged verifier")
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        download = ["run", "download", verification_id, "--repo", repo]
        run_gh([*download, "--name", "desktop-build-identity", "--dir", tmp])
        proof = json.loads((root / "desktop-build-identity.json").read_text())
        require(proof["release_tag"] == tag and proof["rc_version"] == tag[1:], "Wrong RC")
        ref = proof["tools_tag"]
        source = proof["source_sha"]
        require(re.fullmatch("[0-9a-f]{40}", source), "Missing source commit")
        producer = api(f"actions/runs/{proof['run']['id']}")
        sha = producer["head_sha"]
        validate_build_identity(producer, tag, sha, tools_tag=None if ref == tag else ref)
        require(producer["run_attempt"] == proof["run"]["run_attempt"] and
                api(f"commits/refs/tags/{ref}")["sha"] == sha and
                api(f"compare/{sha}...main")["behind_by"] == 0, "Stale producer or unmerged tools")
        refs = api(f"git/matching-refs/tags/{tag}")
        if any(row["ref"] == f"refs/tags/{tag}" for row in refs):
            require(api(f"commits/refs/tags/{tag}")["sha"] == sha, "Conflicting RC tag")
        receipts = root / "receipts"
        run_gh([*download, "--pattern", "version-e2e-*", "--dir", str(receipts)])
        identity = dict(release_tag=tag, build_workflow_sha=sha, build_attempt=str(producer["run_attempt"]),
                        artifacts={a["name"]: str(a["id"]) for a in proof["artifacts"]})
        os.environ["VERIFY_RC_VERSION"] = proof["rc_version"]
        assets = accept(receipts, tag[1:].split("-")[0], source, str(producer["id"]), identity)
        return assets, sha


if __name__ == "__main__":
    repo, tag = os.environ["GITHUB_REPOSITORY"], os.environ["RELEASE_TAG"]
    require(os.environ.get("GITHUB_REF") == "refs/heads/main" and os.environ.get("GITHUB_ACTIONS") == "true",
            "Publish only from the main branch workflow")
    expected, sha = qualify(repo, tag, os.environ["VERIFICATION_RUN_ID"])
    publish(repo, tag, expected, sha)
    print(f"PASS: {tag} is public with all six accepted packages")
