#!/usr/bin/env python3
"""Publish a GitHub RC only when its assets match the Desktop acceptance output."""

import json
import os
import re
import subprocess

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


def publish(repo, tag, expected, gh=run_gh):
    require(RC_TAG.fullmatch(tag), "Automatic publication requires a canonical RC tag")
    require(len(expected) == len(PLATFORMS), "Automatic publication requires all six accepted packages")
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
    publish(os.environ["GITHUB_REPOSITORY"], tag, json.loads(os.environ["ACCEPTED_ASSETS"]))
    print(f"PASS: {tag} is public as a GitHub prerelease with all six accepted packages")
