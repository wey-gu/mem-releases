#!/usr/bin/env python3
"""Require six successful receipts bound to the same candidate and build run."""

import json
import os
from pathlib import Path
import re
import sys

from verify_packaged_desktop import PLATFORM_ARTIFACTS, PLATFORMS, require, runtime_is_ready, validate_server_output
from verify_packaged_desktop import require_release_stamp, validate_windows_package_record


def validate_draft_upload_failure(run, jobs):
    """Qualify built bytes separately from a later GitHub draft upload failure."""
    require(type(run.get("id")) is int and run["id"] > 0, "Missing producer run ID")
    require(run.get("conclusion") == "failure" and isinstance(jobs, list) and jobs,
            "Build did not succeed and has no complete publish-only failure evidence")
    names = [job.get("name") for job in jobs]
    require(len(names) == len(set(names)), "Duplicate producer job")
    required = {"meta", "select-macos-runner", "select-windows-runner", "build-macos-arm64",
                "build-macos-x86_64", "build-windows", "build-linux-deb-appimage", "publish"}
    require(required <= set(names), "Missing required producer job")
    for job in jobs:
        require(job.get("run_id") == run.get("id") and job.get("run_attempt") == run["run_attempt"],
                "Producer job belongs to another run or attempt")
        require(job.get("status") == "completed", "Producer job is not complete")
        expected = {"failure"} if job["name"] == "publish" else (
            {"success"} if job["name"] in required else {"success", "skipped"})
        require(job.get("conclusion") in expected, f"Unsuccessful producer job: {job['name']}")
    publisher = next(job for job in jobs if job["name"] == "publish")
    steps = publisher.get("steps", [])
    by_name = {step.get("name"): step for step in steps}
    require(len(by_name) == len(steps), "Duplicate publisher step")
    draft_step = "Create GitHub release (draft, on this public repo)"
    failed = {step.get("name") for step in steps if step.get("conclusion") == "failure"}
    require(failed == {draft_step}, "Publisher failed outside the draft upload step")
    for name in ("Upload to Cloudflare R2", "Update APT repo", "Publish APT landing",
                 "Verify download delivery (R2 + optional APT + Worker)"):
        require(by_name.get(name, {}).get("conclusion") == "success", f"Unverified publication step: {name}")
    require(all(step.get("conclusion") in {"success", "skipped", "failure"} for step in steps),
            "Incomplete publisher step")


def validate_build_identity(run, release_tag, tools_sha=None, *, jobs=None, tools_tag=None):
    require(run.get("path") == ".github/workflows/release-desktop.yml", "Wrong build workflow")
    require(run.get("status") == "completed", "Build is not complete")
    expected_ref = release_tag
    if tools_tag is not None:
        require(re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+-rc[1-9][0-9]*", release_tag) is not None,
                "Independent tools tags are limited to release candidates")
        require(re.fullmatch(re.escape(f"release-tools/{release_tag[1:]}-r") + r"[1-9][0-9]*", tools_tag) is not None,
                "Tools repair tag belongs to another candidate")
        require(run.get("event") == "workflow_dispatch" and tools_sha is not None,
                "Tools repairs require a manual build and exact tools SHA")
        expected_ref = tools_tag
    tagged_dispatch = (
        run.get("event") == "workflow_dispatch"
        and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+(?:-rc[1-9][0-9]*)?", release_tag) is not None
        and tools_sha is not None
    )
    require((run.get("event") == "push" or tagged_dispatch)
            and run.get("head_branch") == expected_ref, "Build run belongs to another release")
    require(re.fullmatch(r"[0-9a-f]{40}", run.get("head_sha", "")) is not None, "Missing build workflow SHA")
    if tools_sha is not None:
        require(run["head_sha"] == tools_sha, "Build is not the peeled tools tag commit")
    require(type(run.get("run_attempt")) is int and run["run_attempt"] > 0, "Missing build attempt")
    if run.get("conclusion") != "success":
        require(tagged_dispatch and re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", release_tag) is not None,
                "Only immutable direct GA builds can have a draft upload recovery")
        validate_draft_upload_failure(run, jobs)


def accept(root, version, source_sha, build_run_id, identity):
    expected_rc = require_release_stamp(version, identity["release_tag"])
    paths = list(root.rglob("*.json"))
    require(len(paths) == len(PLATFORMS), f"Expected six receipts, found {len(paths)}")
    seen = set()
    accepted_assets = {}
    for path in paths:
        receipt = json.loads(path.read_text())
        platform = receipt.get("platform")
        require(platform in PLATFORMS and platform not in seen, f"Duplicate/unknown platform: {platform}")
        require(receipt.get("schema") == 1 and receipt.get("passed") is True, f"Failed receipt: {path}")
        for name, expected in (("version", version), ("source_sha", source_sha), ("build_run_id", build_run_id)):
            require(receipt.get(name) == expected, f"{name} mismatch: {path}")
        for name in ("release_tag", "build_workflow_sha", "build_attempt"):
            require(receipt.get(name) == identity[name], f"{name} mismatch: {path}")
        require(receipt.get("artifact_id") == identity["artifacts"][PLATFORM_ARTIFACTS[platform]],
                f"Artifact identity mismatch: {path}")
        digest = receipt.get("package_sha256", "")
        require(re.fullmatch(r"[0-9a-f]{64}", digest) is not None,
                f"Missing package digest: {path}")
        require(receipt.get("app_output") == f"Nowledge Mem {version} ({platform})", f"App mismatch: {path}")
        require(receipt.get("build_release_output") == (f"Nowledge Mem {expected_rc} ({platform})" if expected_rc else None),
                f"App RC build identity mismatch: {path}")
        if platform == "win":
            app = receipt.get("app_command", [])
            require(len(app) == 1, "Missing installed Windows executable path")
            validate_windows_package_record(receipt.get("windows_package_registration") or {}, app[0], version)
        server_output = receipt.get("server_output", "")
        validate_server_output(server_output, version, source_sha)
        require(receipt.get("health_details", {}).get("version") == version, f"Runtime mismatch: {path}")
        require(receipt.get("health_details", {}).get("build_sha") == source_sha, f"Runtime SHA mismatch: {path}")
        require(runtime_is_ready(receipt.get("health_details", {})), f"Backend is not ready: {path}")
        require(receipt.get("cli_output") == f"nmem {version}", f"CLI mismatch: {path}")
        name = Path(receipt.get("package", "").replace("\\", "/")).name.replace(" ", ".")
        require(name and name not in accepted_assets, f"Missing or duplicate package name: {path}")
        accepted_assets[name] = f"sha256:{digest}"
        seen.add(platform)
    require(seen == set(PLATFORMS), "Incomplete packaging coverage")
    return accepted_assets


if __name__ == "__main__":
    identity = {"release_tag": os.environ["RELEASE_TAG"], "build_workflow_sha": os.environ["BUILD_WORKFLOW_SHA"],
                "build_attempt": os.environ["BUILD_ATTEMPT"], "artifacts": json.loads(os.environ["ARTIFACTS"])}
    assets = accept(Path(sys.argv[1]), os.environ["VERIFY_VERSION"], os.environ["SOURCE_SHA"],
                    os.environ["BUILD_RUN_ID"], identity)
    if output_path := os.environ.get("GITHUB_OUTPUT"):
        with open(output_path, "a") as output:
            print(f"assets={json.dumps(assets, separators=(',', ':'))}", file=output)
    print("PASS: 6/6 packaged Desktop version receipts")
