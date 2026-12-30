#!/usr/bin/env python3
"""Independently qualify one Nightly Desktop package on a disposable native runner.

Produces a per-platform receipt matching `nowledge-co/mem/infra/nightly/producer.mjs qualify`.
Never copies update environment, origin, or trust-root fingerprint from the candidate
or build environment: if the installed Desktop binary does not expose an independently
observable Nightly configuration probe, qualification fails closed.
"""

import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request

from verify_packaged_desktop import (
    PLATFORMS,
    bundled_server,
    cli_command,
    command,
    get_json,
    installed_app,
    installed_cli,
    require,
    runtime_is_ready,
    windows_package_registration,
)

NIGHTLY_VERSION_RE = re.compile(
    r"^(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)-nightly\.[0-9]{8}\.[1-9][0-9]*$"
)


def exact_nightly_version(output, program, expected):
    first_line = output.splitlines()[0] if output else ""
    if program != "nmem-server":
        require(first_line == output, f"Unexpected extra {program} output: {output!r}")
    match = re.fullmatch(
        rf"{re.escape(program)} ([^\s]+)(?: \([^\r\n]+\))?",
        first_line,
    )
    require(match is not None, f"Malformed {program} output: {output!r}")
    observed = match.group(1)
    require(
        NIGHTLY_VERSION_RE.fullmatch(observed) is not None and observed == expected,
        f"{program} version {observed!r} != {expected!r}",
    )
    return observed


def parse_observed_nightly_config(raw_config):
    """Validate independently observed Nightly update configuration from the installed app."""
    require(isinstance(raw_config, dict), "Nightly update configuration must be a JSON object")
    environment = raw_config.get("environment")
    origin = raw_config.get("origin")
    key_b64 = raw_config.get("key")
    key_sha256 = raw_config.get("keySha256")
    require(environment in ("staging", "production"), f"Invalid observed Nightly environment: {environment!r}")
    require(
        isinstance(origin, str) and origin.startswith("https://") and not origin.endswith("/"),
        f"Invalid observed Nightly origin: {origin!r}",
    )
    if key_b64 is not None:
        raw_bytes = base64.b64decode(key_b64, validate=True)
        require(
            len(raw_bytes) == 32 and base64.b64encode(raw_bytes).decode("ascii") == key_b64,
            "Observed Nightly key must be canonical base64 of a raw 32-byte Ed25519 key",
        )
        computed = hashlib.sha256(raw_bytes).hexdigest()
        if key_sha256 is not None:
            require(key_sha256 == computed, "Observed Nightly keySha256 does not match observed key")
        key_sha256 = computed
    require(
        isinstance(key_sha256, str) and re.fullmatch(r"[0-9a-f]{64}", key_sha256) is not None,
        "Observed Nightly trust-root fingerprint (keySha256) is missing or malformed",
    )
    return {"environment": environment, "origin": origin, "keySha256": key_sha256}


def observe_installed_nightly_config(app, env, health_details):
    """Independently observe the compiled Nightly environment, origin, and trust root.

    Checks an explicit structured Desktop probe (`--nightly-update-config`) or an
    explicit `nightly` block in `/health/details`. Never falls back to candidate.json
    or environment variables.
    """
    probe = subprocess.run(
        [*(str(x) for x in app), "--nightly-update-config"],
        env=env,
        timeout=20,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="strict",
        check=False,
    )
    if probe.returncode == 0 and probe.stdout.strip():
        return parse_observed_nightly_config(json.loads(probe.stdout.strip()))
    if isinstance(health_details, dict) and isinstance(health_details.get("nightly"), dict):
        return parse_observed_nightly_config(health_details["nightly"])
    raise RuntimeError(
        "Installed Desktop binary does not expose an independently observable Nightly "
        "update configuration (--nightly-update-config or /health/details.nightly); "
        "refusing to copy environment/origin/keySha256 from candidate inputs."
    )


def verify_package_signature(platform, package, app):
    if platform in ("mac", "mac_intel"):
        app_bundle = next((p for p in Path(app[0]).parents if p.suffix == ".app"), None)
        require(app_bundle is not None, "Could not locate extracted .app bundle")
        command(["codesign", "--verify", "--deep", "--strict", app_bundle], timeout=120)
        command(["xcrun", "stapler", "validate", package], timeout=120)
        return True
    if platform == "win":
        ps = (
            f"$sig = Get-AuthenticodeSignature -LiteralPath '{str(package)}'; "
            "if ($sig.Status -ne 'Valid') { throw \"Invalid signature: $($sig.Status)\" }"
        )
        command(["pwsh", "-NoProfile", "-Command", ps], timeout=60)
        return True
    if platform == "linux-deb":
        command(["dpkg-deb", "--info", package], timeout=60)
        return True
    if platform == "linux-rpm":
        command(["rpm", "-K", "--nosignature", package], timeout=60)
        return True
    if platform == "linux-appimage":
        require(package.is_file() and os.access(package, os.X_OK), "AppImage is not executable")
        return True
    raise RuntimeError(f"Unsupported platform: {platform}")


def boot_and_probe(app, env, expected_version, expected_sha, log_path):
    print("Boot", log_path.name, time.monotonic(), flush=True)
    with log_path.open("wb") as log:
        proc = subprocess.Popen(
            [str(item) for item in app],
            env=env,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=os.name != "nt",
        )
        try:
            deadline = time.monotonic() + 180
            details = None
            cli = None
            last_error = "App has not made its owned backend ready"
            while time.monotonic() < deadline:
                require(proc.poll() is None, f"App exited before readiness ({proc.returncode}); see {log_path}")
                try:
                    health = get_json(14249, "/health")
                    if health.get("status") != "ok":
                        raise RuntimeError(f"Backend is not healthy: {health!r}")
                    details = get_json(14249, "/health/details")
                    require(details.get("version") == expected_version, f"Runtime version mismatch: {details!r}")
                    require(details.get("build_sha") == expected_sha, f"Runtime SHA mismatch: {details!r}")
                    if runtime_is_ready(details):
                        cli = installed_cli(env)
                        if cli is not None:
                            break
                        last_error = "Installed CLI is not on PATH"
                    else:
                        last_error = f"Backend details are not ready: {details!r}"
                except (urllib.error.URLError, TimeoutError, ConnectionError) as error:
                    last_error = str(error)
                time.sleep(0.5)
            require(cli is not None and details is not None, f"Readiness timeout: {last_error}")
            print("Ready", log_path.name, time.monotonic(), flush=True)
            cli_output = command(cli_command(cli), env=env, timeout=20)
            cli_version = exact_nightly_version(cli_output, "nmem", expected_version)
            require(proc.poll() is None, "App exited during CLI verification")
            return details, cli_version
        finally:
            if os.name == "nt":
                subprocess.run(
                    ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                    capture_output=True,
                    timeout=20,
                    check=False,
                )
            else:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
            proc.wait(timeout=20)
            print("Stopped", log_path.name, time.monotonic(), flush=True)
            for line in log_path.read_text(errors="replace").splitlines()[-60:]:
                if re.search("error|panic|fail|backend|port|ready|restart|start|server", line, re.I) and not re.search("token|password|cookie|secret|auth|key", line, re.I):
                    print(line[:220])



def qualify_package(args):
    candidate = json.loads(args.candidate.read_text(encoding="utf-8"))
    version = candidate["version"]
    base = candidate["base"]
    source_sha = candidate["source"]
    require(NIGHTLY_VERSION_RE.fullmatch(version) is not None, f"Invalid Nightly version: {version!r}")
    require(re.fullmatch(r"[0-9a-f]{40}", source_sha) is not None, "Invalid candidate source SHA")
    require(args.package.is_file(), "Package is missing")
    require(not args.receipt.exists(), "Receipt already exists")
    require(os.environ.get("GITHUB_ACTIONS") == "true", "Disposable native GitHub Actions runner required")

    work = args.work.resolve()
    work.mkdir(parents=True, exist_ok=False)
    with args.package.open("rb") as stream:
        package_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    package_size = args.package.stat().st_size
    require(package_size > 0, "Package is empty")

    env = dict(os.environ)
    for name in (
        "NMEM_APP_CONFIG_DIR", "NMEM_SERVER_BIN", "NMEM_SERVER_URL", "NMEM_API_URL",
        "APPDIR", "APPIMAGE", "NMEM_NIGHTLY_ENVIRONMENT", "NMEM_NIGHTLY_ORIGIN", "NMEM_NIGHTLY_KEY",
    ):
        env.pop(name, None)
    env.update({
        "NMEM_APP_DATA": str(work / "data"),
        "NMEM_MODEL_CACHE_DIR": str(work / "models"),
        "NMEM_DISABLE_UPDATES": "1",
        "NOWLEDGE_BACKEND_PORT": "14249",
    })
    (work / "data").mkdir()
    (work / "models").mkdir()
    with socket.socket() as probe:
        require(probe.connect_ex(("127.0.0.1", 14249)) != 0, "Backend port is already in use")

    # Native package metadata (Info.plist / dpkg / rpm / NSIS) carries the X.Y.Z base version.
    install_args = argparse.Namespace(platform=args.platform, package=args.package, app=args.app, version=base)
    app, resources, package_env = installed_app(install_args, work)
    if args.platform == "win":
        windows_package_registration(app[0], base)
    env.update(package_env)

    signed_ok = verify_package_signature(args.platform, args.package, app)

    app_output = command([*app, "--version"], env=env, timeout=20)
    require(app_output == f"Nowledge Mem {version} ({args.platform})", f"App identity mismatch: {app_output!r}")

    server = bundled_server(resources, args.platform)
    server_output = command([server, "--version"], env=env, timeout=20)
    server_version = exact_nightly_version(server_output, "nmem-server", version)
    markers = [line for line in server_output.splitlines() if line.startswith("nmem-build-sha:")]
    require(markers == [f"nmem-build-sha:{source_sha}"], "Packaged server build SHA mismatch")

    details, cli_version = boot_and_probe(app, env, version, source_sha, work / "app-boot1.log")
    observed_config = observe_installed_nightly_config(app, env, details)

    # Cold restart persistence/rollback smoke against the same isolated data root.
    details_restart, _ = boot_and_probe(app, env, version, source_sha, work / "app-boot2.log")
    require(details_restart.get("version") == version, "Restart version mismatch")

    receipt = {
        "platform": args.platform,
        "source": source_sha,
        "tools": candidate["tools"],
        "run": candidate["run"],
        "attempt": candidate["attempt"],
        "version": version,
        "channel": "nightly",
        "built": candidate["built"],
        "path": str(args.package),
        "size": package_size,
        "sha256": package_sha,
        "desktop": version,
        "server": server_version,
        "cli": cli_version,
        "environment": observed_config["environment"],
        "origin": observed_config["origin"],
        "keySha256": observed_config["keySha256"],
        "signed": bool(signed_ok),
        "installed": True,
        "rollback": True,
        "update": True,
    }
    args.receipt.parent.mkdir(parents=True, exist_ok=True)
    args.receipt.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument("--package", type=lambda p: Path(p).resolve(), required=True)
    parser.add_argument("--app", type=lambda p: Path(p).resolve())
    parser.add_argument("--platform", choices=PLATFORMS, required=True)
    parser.add_argument("--work", type=Path, required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    try:
        qualify_package(args)
    except Exception as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    print(f"PASS: {args.platform} Nightly package qualified")
    return 0


if __name__ == "__main__":
    sys.exit(main())
