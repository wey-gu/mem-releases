#!/usr/bin/env python3
"""Expose only a GitHub prerelease whose assets match installed-package receipts."""

import json
import os
from pathlib import Path
import re
import subprocess
import sys

from verify_packaged_desktop import PLATFORMS, require


RC_TAG = re.compile(r"v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)-rc[1-9][0-9]*")


def accepted_assets(tag, receipts):
    require(RC_TAG.fullmatch(tag), "Automatic publication requires a canonical RC tag")
    assets = {}
    platforms = set()
    for receipt in receipts:
        platform = receipt["platform"]
        require(platform in PLATFORMS and platform not in platforms, f"Unexpected receipt: {platform}")
        require(receipt["release_tag"] == tag and receipt["passed"] is True, f"Unaccepted receipt: {platform}")
        name = Path(receipt["package"].replace("\\", "/")).name.replace(" ", ".")
        digest = receipt["package_sha256"]
        require(name and name not in assets, f"Duplicate or missing package name: {platform}")
        require(re.fullmatch(r"[0-9a-f]{64}", digest), f"Missing package digest: {platform}")
        assets[name] = f"sha256:{digest}"
        platforms.add(platform)
    require(platforms == set(PLATFORMS), "Automatic publication requires all six Desktop package receipts")
    return assets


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


def publish(repo, tag, receipts, gh=run_gh):
    expected = accepted_assets(tag, receipts)
    view = ["release", "view", tag, "--repo", repo, "--json", "tagName,isDraft,isPrerelease,assets"]
    release = json.loads(gh(view))
    verify_release(tag, release, expected)
    if release["isDraft"]:
        gh(["release", "edit", tag, "--repo", repo,
            "--verify-tag", "--draft=false", "--prerelease", "--latest=false"])
        release = json.loads(gh(view))
        verify_release(tag, release, expected)
    require(release["isDraft"] is False, "GitHub RC is still a draft after publication")


if __name__ == "__main__":
    tag = os.environ["RELEASE_TAG"]
    receipts = [json.loads(path.read_text()) for path in Path(sys.argv[1]).rglob("*.json")]
    publish(os.environ["GITHUB_REPOSITORY"], tag, receipts)
    print(f"PASS: {tag} is public as a GitHub prerelease with all six accepted packages")
