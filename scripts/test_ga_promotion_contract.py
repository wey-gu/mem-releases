"""Guard release source-dependency and GA delivery boundaries."""

import os
from pathlib import Path
import re
import shlex
import subprocess
import tempfile
import textwrap
import json
import unittest


ROOT = Path(__file__).resolve().parents[1]
CORE_PLATFORMS = (
    'VERIFY_PLATFORMS="mac,mac-intel,win,linux,linux-deb,linux-appimage"'
)


def bundle_arguments(workflow):
    bash_calls = []
    powershell_calls = []
    for line in workflow.splitlines():
        if "./scripts/build-rust-bundle.sh " in line:
            command = line.split("./scripts/build-rust-bundle.sh ", 1)[1].rstrip('"')
            bash_calls.append(shlex.split(command))
        elif r".\scripts\build-rust-bundle.ps1 " in line:
            command = line.split(r".\scripts\build-rust-bundle.ps1 ", 1)[1]
            powershell_calls.append(shlex.split(command))
    return bash_calls, powershell_calls


def workflow_text(name):
    return (ROOT / ".github" / "workflows" / name).read_text()


def job_section(workflow, job):
    section = workflow.split(f"\n  {job}:\n", 1)[1]
    return re.split(r"\n  [A-Za-z0-9_-]+:\n", section, 1)[0]


def step_script(section, step_name):
    step = section.split(f"name: {step_name}\n", 1)[1]
    body = step.split("        run: |\n", 1)[1]
    lines = []
    for line in body.splitlines():
        if line.strip() and not line.startswith("          "):
            break
        lines.append(line)
    return textwrap.dedent("\n".join(lines)) + "\n"


# Minimal stand-in for `docker buildx imagetools` backed by a JSON file that
# maps image refs (tag or @digest) to manifest digests.
FAKE_DOCKER = r"""#!/usr/bin/env python3
import json, os, sys
state_path = os.environ["FAKE_REGISTRY"]
state = json.load(open(state_path))
args = sys.argv[1:]
with open(os.environ["FAKE_DOCKER_LOG"], "a") as log:
    log.write(json.dumps(args) + "\n")
assert args[:2] == ["buildx", "imagetools"], args
if args[2] == "inspect":
    ref = args[3]
    digest = ref.split("@", 1)[1] if "@" in ref else state.get(ref)
    if digest is None or ("@" in ref and digest not in state.values()):
        sys.stderr.write(f"ERROR: {ref}: not found\n")
        sys.exit(1)
    if "--format" in args:
        print(json.dumps({"digest": digest}))
    else:
        print(f"Name: {ref}\nDigest: {digest}")
elif args[2] == "create":
    tags = [args[i + 1] for i, a in enumerate(args) if a == "-t"]
    src = args[-1]
    digest = src.split("@", 1)[1]
    digest = os.environ.get("FAKE_RETAG_DIGEST", digest)
    for tag in tags:
        state[tag] = digest
    json.dump(state, open(state_path, "w"))
else:
    sys.exit(2)
"""


# Stand-in for `cosign verify`: records the call; FAKE_COSIGN_FAIL=1 means
# "no valid signature".
FAKE_COSIGN = r"""#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_DOCKER_LOG"], "a") as log:
    log.write(json.dumps(["cosign"] + sys.argv[1:]) + "\n")
sys.exit(1 if os.environ.get("FAKE_COSIGN_FAIL") else 0)
"""

SIGNER_RE = ("^https://github\\.com/wey-gu/mem-releases/\\.github/workflows/"
             "(release-docker|release-docker-updater|promote-gpu-variant)\\.yml@")


def fake_tools(test, registry):
    tmp = Path(tempfile.mkdtemp())
    test.addCleanup(subprocess.run, ["rm", "-rf", str(tmp)])
    for name, body in (("docker", FAKE_DOCKER), ("cosign", FAKE_COSIGN)):
        tool = tmp / name
        tool.write_text(body)
        tool.chmod(0o755)
    state = tmp / "registry.json"
    state.write_text(json.dumps(registry))
    log = tmp / "docker.log"
    log.write_text("")
    env = dict(os.environ, PATH=str(tmp) + os.pathsep + os.environ["PATH"],
               FAKE_REGISTRY=str(state), FAKE_DOCKER_LOG=str(log),
               GITHUB_STEP_SUMMARY=str(tmp / "summary"))
    return tmp, state, log, env


class GAPromotionContractTest(unittest.TestCase):
    def test_mobile_upload_defaults_apply_only_to_ga_promotion(self):
        import yaml

        ga = yaml.safe_load(workflow_text("promote-mobile-to-ga.yml"))[True]["workflow_dispatch"]["inputs"]
        build = yaml.safe_load(workflow_text("release-mobile.yml"))[True]["workflow_dispatch"]["inputs"]
        self.assertIs(ga["publish"]["default"], True)
        self.assertIs(ga["distribute"]["default"], True)
        self.assertIs(build["publish"]["default"], False)

    def test_release_bundle_commands_select_public_production_channel(self):
        for name, expected_bash, expected_powershell in (
            ("release-desktop.yml", 4, 2),
            ("test-windows-bazel.yml", 1, 0),
        ):
            workflow = (ROOT / ".github" / "workflows" / name).read_text()
            bash_calls, powershell_calls = bundle_arguments(workflow)
            self.assertEqual(len(bash_calls), expected_bash, name)
            self.assertEqual(len(powershell_calls), expected_powershell, name)
            for args in bash_calls:
                with self.subTest(workflow=name, args=args):
                    self.assertNotIn("--bazel-hawdb-server", args, "Production cannot unconditionally pass --bazel-hawdb-server")
                    # The macOS x86_64 leg drops the Bazel public binaries only
                    # when cross-compiled on Apple Silicon (the script refuses
                    # them for a non-native target); see the x86_64 test below.
                    self.assertTrue("--bazel-public-binaries" in args
                                    or (args[-1] == '${bazel_flag:+$bazel_flag}'
                                        and "x86_64-apple-darwin" in args), args)
                    self.assertIn("--channel", args)
                    self.assertEqual(sum(arg == "--channel" or arg.startswith("--channel=")
                                         for arg in args), 1, "Production channel must be unique")
                    self.assertEqual(args[args.index("--channel") + 1], "production")
            for args in powershell_calls:
                with self.subTest(workflow=name, args=args):
                    self.assertIn("-Channel", args)
                    self.assertEqual(sum(arg.lower() == "-channel" or arg.lower().startswith("-channel:")
                                         for arg in args), 1, "Production channel must be unique")
                    self.assertEqual(args[args.index("-Channel") + 1], "production")

    def test_bazel_hawdb_server_is_scoped_to_bench_and_nightly_native_cpu(self):
        bench = workflow_text("macos-self-hosted-bench.yml")
        self.assertIn('"mini-arm64-bazel-server"', bench)
        self.assertIn('"intel-x86_64-bazel-server"', bench)
        self.assertIn('"bundle_flags": "--bazel-public-binaries --bazel-hawdb-server"', bench)
        self.assertIn('[[ "$minos" == "12.0" ]]', bench)

        release = workflow_text("release-desktop.yml")
        guard = 'if [[ "${{ needs.meta.outputs.is_nightly }}" == "true" ]] && grep -q \'release-macos-server\' scripts/build-rust-bundle.sh; then'
        for job in ("build-macos-arm64", "build-linux-deb-appimage"):
            section = job_section(release, job)
            self.assertIn(guard, section, f"{job} must gate --bazel-hawdb-server to nightlies with release-macos-server support")
            self.assertIn('bazel_server_flag="--bazel-hawdb-server"', section)
            self.assertIn('${bazel_server_flag:+"$bazel_server_flag"}', section)
        for job in ("build-macos-x86_64", "build-linux-vulkan", "build-windows", "build-windows-vulkan"):
            section = job_section(release, job)
            self.assertNotIn("--bazel-hawdb-server", section, f"{job} must not enable --bazel-hawdb-server")

    def test_bundle_arguments_admitted_by_recorded_product_source(self):
        source_root = os.environ.get("NMEM_RELEASE_SOURCE_ROOT")
        if not source_root:
            self.skipTest("Set NMEM_RELEASE_SOURCE_ROOT to validate the frozen private product source")
        source = (Path(source_root) / "nowledge-graph/scripts/build-rust-bundle.sh").read_text()
        embed_root = Path(source_root) / "nmem-rs/crates/nmem-embed"
        self.assertIn('[[bin]]\nname = "nmem-models"', (embed_root / "Cargo.toml").read_text())
        self.assertIn('"fetch" => {', (embed_root / "src/bin/models_cli.rs").read_text())
        self.assertIn('name: "qwen3-embedding-0.6b-q8_0"', (embed_root / "src/registry.rs").read_text())
        marker = "# ----------------------------------------------------------------------------\n# Configuration / paths"
        self.assertIn(marker, source, "Source admission boundary changed; review the extraction")
        admission = source.split(marker, 1)[0]
        probe = admission + '\nprintf "admitted:%s:%s:%s\\n" "$CHANNEL" "$BAZEL_PUBLIC_BINARIES" "$BAZEL_HAWDB_SERVER"\n'
        for name in ("release-desktop.yml", "test-windows-bazel.yml"):
            workflow = (ROOT / ".github" / "workflows" / name).read_text()
            for args in bundle_arguments(workflow)[0]:
                with self.subTest(workflow=name, args=args):
                    result = subprocess.run(["bash", "-c", probe, "bundle-admission", *args],
                                            capture_output=True, text=True, check=False)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(result.stdout.splitlines()[-1], "admitted:production:true:false")
                    rejected = subprocess.run(
                        ["bash", "-c", probe, "bundle-admission", *args, "--bazel-hawdb-server"],
                        capture_output=True, text=True, check=False,
                    )
                    self.assertNotEqual(rejected.returncode, 0)
                    self.assertIn("requires --channel nightly", rejected.stderr)

    def test_public_hawdb_does_not_require_private_credentials(self):
        workflows = ("release-desktop.yml", "test-windows-bazel.yml", "build-rust-bundle.yml")
        for name in workflows:
            with self.subTest(workflow=name):
                workflow = (ROOT / ".github" / "workflows" / name).read_text()
                for obsolete in ("SKEIN_REPO_SSH_KEY", "webfactory/ssh-agent",
                                 "git@github.com:nowledge-co/hawdb.git"):
                    self.assertFalse(obsolete in workflow, f"{name} still requires {obsolete}")
                self.assertIn("repository: nowledge-co/mem", workflow)
                self.assertIn("secrets.MEM_REPO_TOKEN", workflow)

    def test_hawdb_checkout_uses_the_exact_source_gitlink(self):
        expected_sha = "1519433bb70900bf3f51f5a3ed93de0873072713"
        for name in ("release-desktop.yml", "test-windows-bazel.yml"):
            workflow = (ROOT / ".github" / "workflows" / name).read_text()
            checkout = workflow.split("name: Checkout HawDB dependency\n", 1)[1].split(
                "\n      - ", 1
            )[0]
            self.assertIn("if: steps.desktop_dependency.outputs.sha != ''", checkout)
            self.assertIn("repository: nowledge-co/hawdb", checkout)
            self.assertRegex(
                checkout,
                r'(?m)^          ref: "?\$\{\{ steps\.desktop_dependency\.outputs\.sha \}\}"?$',
            )
            self.assertIn("persist-credentials: false", checkout)
            self.assertNotIn("ssh-key:", checkout)
            self.assertNotIn("token:", checkout)
            resolver = workflow.split("        id: desktop_dependency\n", 1)[1].split(
                "\n      - ", 1
            )[0]
            script = "\n".join(
                line[10:] for line in resolver.split("        run: |\n", 1)[1].splitlines()
            )
            crates_io = 'source = "registry+https://github.com/rust-lang/crates.io-index"'
            locks = {
                "registry": f'[[package]]\nname = "hawdb"\nversion = "0.8.0"\n{crates_io}\nchecksum = "ab"\n',
                "registry-twice": (f'[[package]]\nname = "hawdb"\nversion = "0.8.0"\n{crates_io}\n'
                                   f'[[package]]\nname = "hawdb"\nversion = "0.7.0"\n{crates_io}\n'),
                "git-source": '[[package]]\nname = "hawdb"\nversion = "0.8.0"\nsource = "git+https://example.invalid/hawdb"\n',
                "archive": ('[[package]]\nname = "hawdb"\nversion = "0.8.0"\n'
                            f'source = "git+https://github.com/nowledge-co/hawdb.git?rev={expected_sha}#{expected_sha}"\n'),
                "other-only": f'[[package]]\nname = "hawdb-adapter"\nversion = "0.8.0"\n{crates_io}\n',
            }
            cases = ((True, "gitlink"), (False, "missing"), (True, "blob"), (True, "missing"),
                     (True, "registry"), (True, "registry-twice"), (True, "git-source"),
                     (True, "other-only"))
            if name == "release-desktop.yml":
                cases += ((True, "archive"),)
            for has_contract, entry_kind in cases:
                with (
                    self.subTest(workflow=name, has_contract=has_contract, entry_kind=entry_kind),
                    tempfile.TemporaryDirectory() as directory,
                ):
                    root = Path(directory)
                    source_script = root / "nowledge-graph" / "scripts" / "build-rust-bundle.sh"
                    source_script.parent.mkdir(parents=True)
                    source_script.write_text("--init-desktop-https\n" if has_contract else "legacy source\n")
                    git_env = {
                        **os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                    }

                    def git(*args):
                        return subprocess.run(["git", *args], cwd=root, env=git_env, check=True,
                                              capture_output=True, text=True)

                    git("init", "-q")
                    git("add", "nowledge-graph")
                    if entry_kind == "gitlink":
                        git("update-index", "--add", "--cacheinfo", f"160000,{expected_sha},hawdb")
                    elif entry_kind == "blob":
                        (root / "hawdb").write_text("This is not a dependency gitlink.\n")
                        git("add", "hawdb")
                    elif entry_kind in locks:
                        (root / "nmem-rs").mkdir()
                        (root / "nmem-rs" / "Cargo.lock").write_text(locks[entry_kind])
                        git("add", "nmem-rs")
                    git("-c", "user.name=Release Contract", "-c", "user.email=release-contract@example.invalid",
                        "commit", "--no-gpg-sign", "-qm", "Record candidate dependency")
                    output = root / "github-output"
                    if name == "release-desktop.yml":
                        self.assertIn("TOOLS_SHA: ${{ github.sha }}", resolver)
                        self.assertIn("scripts/resolve-desktop-dependency.sh?ref=$TOOLS_SHA", script)
                        candidate = git("rev-parse", "HEAD").stdout.strip()
                        command = ["bash", str(ROOT / "scripts" / "resolve-desktop-dependency.sh"),
                                   str(root), candidate]
                    else:
                        command = ["bash", "-c", script]
                    result = subprocess.run(command, cwd=root, check=False,
                                            env={**git_env, "GITHUB_OUTPUT": str(output)},
                                            capture_output=True, text=True)
                    expected = {
                        "gitlink": f"mode=gitlink\nsha={expected_sha}\n",
                        # nowledge-co/mem#7222: crates.io HawDB, no checkout.
                        "registry": "mode=registry\n",
                        "archive": f"mode=archive\nhawdb_rev={expected_sha}\n",
                    }
                    if has_contract and entry_kind not in expected:
                        self.assertNotEqual(
                            result.returncode, 0, "Malformed source dependency must stop checkout"
                        )
                        self.assertFalse(output.exists())
                    else:
                        self.assertEqual(result.returncode, 0, result.stderr)
                        self.assertEqual(output.read_text() if output.exists() else "",
                                         expected[entry_kind] if has_contract else "")

    def test_desktop_preflight_checks_the_tools_commit_the_rc_will_use(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            source = root / "mem"
            tools = root / "release-tools"
            source.mkdir()
            tools.mkdir()
            env = {
                **os.environ, "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull,
                "GIT_AUTHOR_NAME": "Release Contract", "GIT_AUTHOR_EMAIL": "author@example.invalid",
                "GIT_COMMITTER_NAME": "Release Contract", "GIT_COMMITTER_EMAIL": "committer@example.invalid",
            }

            def git(repo, *args):
                return subprocess.run(["git", "-C", str(repo), *args], env=env, check=True,
                                      capture_output=True, text=True).stdout.strip()

            def commit(repo):
                git(repo, "add", ".")
                git(repo, "commit", "--no-gpg-sign", "-qm", "fixture snapshot")
                return git(repo, "rev-parse", "HEAD")

            git(source, "init", "-q")
            bundle = source / "nowledge-graph/scripts/build-rust-bundle.sh"
            bundle.parent.mkdir(parents=True)
            bundle.write_text("--init-desktop-https\n")
            lock = source / "nmem-rs/Cargo.lock"
            lock.parent.mkdir()
            dependency = "080bf3713c696a80f8958345551b9cdec5fba825"
            lock.write_text(f'[[package]]\nname = "hawdb"\nversion = "0.8.0"\n'
                            f'source = "git+https://github.com/nowledge-co/hawdb.git?rev={dependency}#{dependency}"\n')
            release_sha = commit(source)
            lock.write_text('[[package]]\nname = "hawdb"\nversion = "0.8.0"\nsource = "invalid"\n')
            unrelated_head = commit(source)

            git(tools, "init", "-q")
            scripts = tools / "scripts"
            scripts.mkdir()
            resolver = scripts / "resolve-desktop-dependency.sh"
            resolver.write_text("exit 1\n")
            rejected_tools = commit(tools)
            git(tools, "tag", "release-tools/rejected", rejected_tools)
            resolver.write_text((ROOT / "scripts/resolve-desktop-dependency.sh").read_text())
            accepted_tools = commit(tools)
            git(tools, "tag", "v0.10.135-rc2", accepted_tools)
            git(tools, "update-ref", "refs/remotes/origin/main", accepted_tools)
            wrapper = scripts / "preflight-desktop-dependency.sh"
            wrapper.write_text((ROOT / "scripts/preflight-desktop-dependency.sh").read_text())
            workflow_output = root / "github-output"

            def preflight(ref, sha=release_sha):
                return subprocess.run(["bash", str(wrapper), str(source), ref, sha], check=False,
                                      capture_output=True, text=True,
                                      env={**env, "GITHUB_OUTPUT": str(workflow_output)})

            for ref in (accepted_tools, "refs/tags/v0.10.135-rc2"):
                with self.subTest(ref=ref):
                    result = preflight(ref)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn(accepted_tools, result.stderr)
                    self.assertEqual(result.stdout, f"mode=archive\nhawdb_rev={dependency}\n")
            old = preflight("release-tools/rejected")
            self.assertNotEqual(old.returncode, 0)
            self.assertIn(rejected_tools, old.stderr)
            self.assertIn(f"Tools commit {accepted_tools} accepts this source", old.stderr)
            self.assertEqual(old.stdout, "")
            self.assertNotEqual(preflight(accepted_tools, unrelated_head).returncode, 0)
            self.assertEqual(preflight("main").returncode, 2)
            self.assertFalse(workflow_output.exists())

    def test_build_initialization_uses_source_contract_before_cargo_and_propagates_failure(self):
        workflow = (ROOT / ".github" / "workflows" / "release-desktop.yml").read_text()
        windows = workflow.split("\n  build-windows:\n", 1)[1].split("\n  build-linux-deb-appimage:\n", 1)[0]
        anchor = "initialize_windows_path_dependencies"
        definitions = re.findall(
            rf"^      - &{anchor}\n(?P<step>(?:^        .*\n|^\n)+)",
            workflow, re.MULTILINE,
        )
        self.assertEqual(len(definitions), 1, "The shared Windows step must have one definition")
        step = definitions[0]
        self.assertIn("        shell: bash\n", step)
        script = "\n".join(line[10:] for line in step.split("        run: |\n", 1)[1].splitlines())
        self.assertIn(f"- &{anchor}\n{step}", windows)
        # Path dependencies must exist before any target-cache restore (if the
        # job still has one) and before Cargo builds the backend.
        if "uses: Swatinem/rust-cache@v2" in windows:
            self.assertLess(windows.index(f"&{anchor}"),
                            windows.index("uses: Swatinem/rust-cache@v2"))
        self.assertLess(windows.index(f"&{anchor}"),
                        windows.index("name: Build Rust backend bundle (Windows)"))
        self.assertLess(windows.index("Initialize Rust path dependencies before cache restore"),
                        windows.index("Resolve or repair the PDFium runtime cache"))
        vulkan = workflow.split("\n  build-windows-vulkan:\n", 1)[1].split("\n  build-linux-vulkan:\n", 1)[0]
        if "uses: Swatinem/rust-cache@v2" in vulkan:
            self.assertLess(vulkan.index("*initialize_windows_path_dependencies"),
                            vulkan.index("uses: Swatinem/rust-cache@v2"))
        self.assertLess(vulkan.index("*initialize_windows_path_dependencies"),
                        vulkan.index("name: Build Rust backend bundle"))

        scripts_by_job = {"windows": script, "windows-vulkan": script}
        bundle = (ROOT / ".github" / "workflows" / "build-rust-bundle.yml").read_text()
        self.assertLess(bundle.index("Install Rust backend build toolchain (macOS)"),
                        bundle.index("cargo run"))
        self.assertIn("cargo run -p nmem-embed --bin nmem-models -- fetch", bundle)
        for name in ("test-windows-bazel.yml", "build-rust-bundle.yml"):
            standalone = (ROOT / ".github" / "workflows" / name).read_text()
            definitions = re.findall(
                r"^      - name: Initialize Rust path dependencies before cache restore\n"
                r"(?P<step>(?:^        .*\n|^\n)+)",
                standalone, re.MULTILINE,
            )
            self.assertEqual(len(definitions), 1, name)
            standalone_step = definitions[0]
            self.assertIn("        shell: bash\n", standalone_step, name)
            self.assertLess(standalone.index("Initialize Rust path dependencies before cache restore"),
                            standalone.index("uses: Swatinem/rust-cache@v2"), name)
            self.assertLess(standalone.index("Initialize Rust path dependencies before cache restore"),
                            standalone.index("cargo clean" if name.startswith("test-") else "cargo run"), name)
            scripts_by_job[name] = "\n".join(
                line[10:] for line in standalone_step.split("        run: |\n", 1)[1].splitlines()
            )

        # Vulkan resolves the YAML alias to this exact mapping. Exercise both
        # consumers so moving the definition cannot silently select a legacy step.
        for job, has_helper, status in (
            (job, has_helper, status)
            for job in scripts_by_job
            for has_helper, status in ((True, 0), (True, 37), (False, 0), (False, 41))
        ):
            with self.subTest(job=job, has_helper=has_helper, status=status), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                (root / "scripts").mkdir()
                if has_helper:
                    helper = root / "scripts" / "init-release-rust-submodules.sh"
                    helper.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$@" > called-contract\n'
                                      f'exit {status}\n')
                    helper.chmod(0o755)
                (root / "bin").mkdir()
                git = root / "bin" / "git"
                git.write_text('#!/usr/bin/env bash\nprintf "%s\\n" "$@" > called-legacy\n'
                               f'exit {0 if has_helper else status}\n')
                git.chmod(0o755)
                result = subprocess.run(["bash", "-c", scripts_by_job[job]], cwd=root, check=False,
                                        env={**os.environ, "RUNNER_TEMP": str(root / "runner"),
                                             "GITHUB_ENV": str(root / "github-env"),
                                             "PATH": str(root / "bin") + os.pathsep + os.environ["PATH"]},
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, status, result.stderr)
                if has_helper:
                    self.assertTrue((root / "called-contract").is_file(), "Source-owned contract was not invoked")
                    self.assertEqual((root / "called-contract").read_text(), "--init-https\n")
                    self.assertFalse((root / "called-legacy").exists())
                else:
                    self.assertFalse((root / "called-contract").exists())
                    self.assertIn("submodule\nupdate\n--init\n--depth\n1\nupstream_forks/ladybug\nupstream_forks/rig\n",
                                  (root / "called-legacy").read_text())
                if job != "build-rust-bundle.yml":
                    self.assertIn("XDG_CACHE_HOME=", (root / "github-env").read_text())

    def test_desktop_promotion_does_not_deploy_backbone(self):
        for name in ("promote-rc-to-ga.yml", "finish-ga-release.yml"):
            with self.subTest(workflow=name):
                workflow = (ROOT / ".github" / "workflows" / name).read_text()
                self.assertNotIn("update-latest-version.js", workflow)
                self.assertNotIn("wrangler deploy", workflow)
                self.assertIn(CORE_PLATFORMS, workflow)
                self.assertIn("VERIFY_SCOPE", workflow)
                self.assertIn("node ../scripts/verify-ga-delivery.mjs", workflow)
                self.assertIn("uses: actions/checkout@v4", workflow)

    def test_publish_paths_preflight_before_upload_and_limit_duplicate_probes(self):
        for name in ("promote-rc-to-ga.yml", "release-desktop.yml"):
            with self.subTest(workflow=name):
                workflow = (ROOT / ".github" / "workflows" / name).read_text()
                publish = workflow.split("\n  promote-desktop:\n" if name.startswith("promote") else "\n  publish:\n", 1)[1]
                self.assertLess(publish.index("Pre-flight desktop version and APT policy"),
                                publish.index("Upload to Cloudflare R2"))
                self.assertIn("node scripts/verify-ga-delivery.mjs --preflight", publish)
                self.assertIn('VERIFY_SCOPE="$health_scope" timeout', publish)
                self.assertIn("health_scope='latest'", publish)
                self.assertIn('name: Refuse an existing GA Release', workflow)

        promote = (ROOT / ".github" / "workflows" / "promote-rc-to-ga.yml").read_text()
        validate = promote.split("\n  validate:\n", 1)[1].split("\n  promote-docker:\n", 1)[0]
        self.assertIn('Pre-flight desktop policy before any promotion job', validate)
        self.assertIn('node scripts/verify-ga-delivery.mjs --preflight', validate)
        self.assertIn('Older desktop GA cannot move Docker :latest', validate)
        self.assertIn('node scripts/assert-fresh-r2-version.mjs "$GA" core', validate)
        self.assertIn('gh release list -R', validate)

        direct = (ROOT / ".github" / "workflows" / "release-desktop.yml").read_text()
        meta = direct.split("\n  meta:\n", 1)[1].split("\n  build-macos-arm64:\n", 1)[0]
        self.assertIn('Pre-flight GA policy before build and optional Vulkan jobs', meta)
        self.assertIn('Refuse an existing GA Release before build and Vulkan jobs', meta)
        self.assertIn('node scripts/assert-fresh-r2-version.mjs "$VERSION" all', meta)

    def test_partial_recovery_does_not_require_deferred_rpm(self):
        workflow = (
            ROOT / ".github" / "workflows" / "finish-ga-release.yml"
        ).read_text()
        self.assertNotIn('steps.rename.outputs.rpm', workflow)
        self.assertNotIn('x86_64-unknown-linux-gnu.rpm', workflow)
        self.assertIn('name: Create draft GA GitHub release', workflow)
        self.assertIn('name: Refuse to modify a published GA Release', workflow)
        self.assertIn('node scripts/upload-draft-release-assets.mjs', workflow)
        self.assertIn('VERIFY_SCOPE="$health_scope" timeout', workflow)
        self.assertIn("desktop_upgrade_pause_active:", workflow)
        self.assertIn("node ../scripts/verify-upgrade-pause.mjs", workflow)
        self.assertIn("node ../scripts/verify-ga-delivery.mjs --staged-while-paused", workflow)

    def test_desktop_update_control_uses_named_secret_store_operator(self):
        workflow = (ROOT / '.github/workflows/desktop-update-control.yml').read_text()
        worker = (ROOT / 'scripts/desktop-update-operator-worker.mjs').read_text()
        config = (ROOT / 'wrangler.desktop-update-operator.jsonc').read_text()
        self.assertIn("startsWith(inputs.action, 'preview_') && 'desktop-preview-publish' || 'release-publish'", workflow)
        self.assertIn('expected_revision', workflow)
        self.assertIn('operation_id', workflow)
        self.assertIn('Delete short-lived operator Worker', workflow)
        self.assertIn('result.actor !== env.OPERATOR_NAME', worker)
        self.assertIn('DESKTOP_UPDATE_OPERATOR_TOKENS_STORE', worker)
        self.assertIn('nmem_backbone__production__desktop_update_operators__v1', config)
        self.assertIn('CLOUDFLARE_SECRETS_STORE_API_TOKEN', workflow)
        self.assertIn('Upload the authority receipt', workflow)

    def test_desktop_update_control_completes_only_a_verified_published_candidate(self):
        workflow = (ROOT / '.github/workflows/desktop-update-control.yml').read_text()
        worker = (ROOT / 'scripts/desktop-update-operator-worker.mjs').read_text()
        self.assertIn('options: [status, stop, recover, complete, prepare, publish,', workflow)
        self.assertIn('preview_grant, preview_revoke, preview_publish, preview_withdraw]', workflow)
        self.assertIn("['stop', 'recover', 'complete', 'prepare', 'publish',", worker)
        self.assertIn("'preview_grant', 'preview_revoke', 'preview_publish', 'preview_withdraw']", worker)
        self.assertIn('stop) next_mode="stopped"', workflow)
        self.assertIn('complete requires an observed published mode', workflow)
        self.assertIn("jq '.candidate' /tmp/pre-state.json", workflow)
        self.assertIn('node scripts/verify-ga-delivery.mjs', workflow)
        self.assertIn('node scripts/verify-controlled-desktop-update.mjs', workflow)
        self.assertIn('complete) next_mode="completed"', workflow)
        self.assertIn("'.stable_version == $ga and .candidate_version == null'", workflow)
        self.assertIn(
            "'.stable.version == $ga and .candidate == null and .previous.version == $previous'",
            workflow,
        )

    def test_preview_resolves_the_original_artifacts_from_a_successful_acceptance(self):
        workflow = workflow_text("desktop-update-control.yml")
        self.assertNotIn("stage-desktop-preview:", workflow_text("desktop-version-e2e.yml"))
        self.assertNotIn("desktop-preview-manifest --dir", workflow)
        self.assertIn("'.preview == $expected[0]'", workflow)
        self.assertLess(workflow.index("name: Read and validate exact pre-state"),
                        workflow.index("name: Prepare the private preview in this publish job"))
        self.assertLess(workflow.index("name: Prepare the private preview in this publish job"),
                        workflow.index("name: Apply one audited authority transition"))
        self.assertIn("if: inputs.action != 'status' && !startsWith(inputs.action, 'preview_')",
                      workflow.split("name: Upload the authority receipt", 1)[1])
        shell = step_script(job_section(workflow, "operate"), "Resolve the accepted Desktop preview build")
        repo = "wey-gu/mem-releases"
        operation = {"verification_run_id": "123", "version": "1.1.0-rc2", "source_sha": "a" * 40}
        identity = {
            "source_sha": operation["source_sha"], "rc_version": operation["version"],
            "release_tag": "v" + operation["version"],
            "run": {"id": 456, "run_attempt": 2, "head_sha": "b" * 40, "status": "completed",
                    "conclusion": "success", "repository": {"full_name": repo},
                    "path": ".github/workflows/release-desktop.yml", "created_at": "2026-12-03T12:00:00Z"},
            "artifacts": [{"name": name, "id": art, "expired": False}
                          for name, art in (("macos-arm64", 789), ("macos-x86_64", 790))],
        }
        run = {"id": 123, "repository": {"full_name": repo}, "head_repository": {"full_name": repo},
               "head_branch": "main", "path": ".github/workflows/desktop-version-e2e.yml",
               "event": "workflow_dispatch", "status": "completed", "conclusion": "success", "run_attempt": 3}
        accepted = {"name": "accepted", "status": "completed", "conclusion": "success",
                    "run_id": 123, "run_attempt": 3}
        for case, run_changes, job_changes in (
            ("qualified", {}, {}), ("fork", {"head_repository": {"full_name": "other/repo"}}, {}),
            ("skipped acceptance", {}, {"conclusion": "skipped"}), ("stale attempt", {}, {"run_attempt": 2}),
        ):
            with self.subTest(case=case), tempfile.TemporaryDirectory() as temporary:
                root = Path(temporary)
                gh = root / "gh"
                gh.write_text(textwrap.dedent("""\
                    #!/bin/sh
                    case "$*" in
                      *"/attempts/3/jobs?"*) printf '%s' "$TEST_JOB" ;;
                      api*) printf '%s' "$TEST_RUN" ;;
                      *"--name desktop-build-identity"*) printf '%s' "$TEST_BUILD" > "$TEST_IDENTITY" ;;
                      *"--name version-e2e-mac"*) exit 0 ;;
                      *) exit 2 ;;
                    esac
                    """))
                gh.chmod(0o755)
                evidence = root / "evidence"
                output = root / "output"
                env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"], REPO=repo,
                           PREVIEW_OPERATION=json.dumps(operation), TEST_RUN=json.dumps({**run, **run_changes}),
                           TEST_JOB=json.dumps({"jobs": [{**accepted, **job_changes}]}),
                           TEST_BUILD=json.dumps(identity), GITHUB_OUTPUT=str(output),
                           TEST_IDENTITY=str(evidence / "desktop-build-identity.json"))
                result = subprocess.run(["bash", "-c", shell.replace("/tmp/preview", str(evidence))],
                                        env=env, capture_output=True, text=True)
                if case == "qualified":
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertEqual(output.read_text().splitlines(), ["build_run_id=456", "artifact_ids=789,790"])
                else:
                    self.assertNotEqual(result.returncode, 0)
                    self.assertFalse(output.exists())

    def test_prepare_release_visibility_requires_explicit_public_recovery(self):
        section = job_section(workflow_text('desktop-update-control.yml'), 'operate')
        shell = step_script(section, 'Build exact candidate manifest')
        cases = [
            ('draft-default', True, False, False, 6, 'v0.10.124', True),
            ('public-default', False, False, False, 6, 'v0.10.124', False),
            ('public-recovery', False, False, True, 6, 'v0.10.124', True),
            ('draft-recovery', True, False, True, 6, 'v0.10.124', True),
            ('prerelease', False, True, True, 6, 'v0.10.124', False),
            ('missing-package', False, False, True, 5, 'v0.10.124', False),
            ('extra-package', False, False, True, 7, 'v0.10.124', False),
            ('wrong-version', False, False, True, 6, 'v0.10.123', False),
            ('missing-visibility', None, False, True, 6, 'v0.10.124', False),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            gh = root / 'gh'
            gh.write_text('#!/bin/sh\ncat "$FAKE_RELEASE"\n')
            gh.chmod(0o755)
            node = root / 'node'
            node.write_text('#!/bin/sh\nprintf touched >> "$NODE_MARKER"\n')
            node.chmod(0o755)
            for name, draft, prerelease, recovery, count, tag, admitted in cases:
                with self.subTest(name=name):
                    release = root / 'release.json'
                    release.write_text(json.dumps({'isDraft': draft, 'isPrerelease': prerelease,
                                                   'tagName': tag, 'assets': [{}] * count}))
                    marker = root / 'node-marker'
                    marker.unlink(missing_ok=True)
                    env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ['PATH'],
                               GA='0.10.124', REPO='wey-gu/mem-releases',
                               ALLOW_PUBLISHED_GA=str(recovery).lower(), FAKE_RELEASE=str(release),
                               NODE_MARKER=str(marker), SOURCE_SHA='a' * 40,
                               RELEASE_NOTES='https://mem.nowledge.co/changelog',
                               PUB_DATE='2026-11-26T00:00:00Z')
                    result = subprocess.run(['bash', '-c', shell.replace('/tmp/ga-release.json',
                                                                        str(root / 'selected.json'))],
                                            env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode == 0, admitted, result.stderr)
                    self.assertEqual(marker.exists(), admitted)

    def test_preview_preflight_refuses_ineligible_state_before_private_uploads(self):
        section = job_section(workflow_text("desktop-update-control.yml"), "operate")
        shell = step_script(section, "Read and validate exact pre-state")
        stable = {"version": "1.0.0"}
        tests = (
            ("stable", None, None, 42, True),
            ("stable", None, {"version": "1.1.0-rc9"}, 42, True),
            ("stable", None, {"version": "1.1.0-rc11"}, 42, False),
            ("stable", None, None, 41, False),
            ("held", None, None, 42, False),
            ("stopped", None, None, 42, False),
            ("published", {"version": "1.1.0"}, None, 42, False),
        )
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            node = root / "node"
            node.write_text('#!/bin/sh\nprintf "%s" "$TEST_PRE_STATE" > "$TEST_PRE_STATE_FILE"\n')
            node.chmod(0o755)
            pre_state = root / "pre-state.json"
            for mode, candidate, preview, revision, allowed in tests:
                with self.subTest(mode=mode, candidate=candidate, preview=preview, revision=revision):
                    state = {"mode": mode, "stable": stable, "candidate": candidate,
                             "preview": preview, "revision": revision}
                    env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"],
                               ACTION="preview_publish", EXPECTED_MODE=mode, EXPECTED_REVISION="42",
                               EXPECTED_STABLE_VERSION=stable["version"], TEST_PRE_STATE=json.dumps(state),
                               TEST_PRE_STATE_FILE=str(pre_state), PREVIEW_OPERATION='{"version":"1.1.0-rc10"}')
                    result = subprocess.run(["bash", "-c", shell.replace("/tmp/pre-state.json", str(pre_state))],
                                            env=env, capture_output=True, text=True)
                    self.assertEqual(result.returncode == 0, allowed, result.stderr)

    def test_public_ga_recovery_is_rejected_outside_prepare(self):
        section = job_section(workflow_text('desktop-update-control.yml'), 'operate')
        shell = step_script(section, 'Validate the explicit operation boundary')
        env = dict(os.environ, ACTION='status', OPERATOR_NAME='hawkingrei', ALLOW_PUBLISHED_GA='true')
        result = subprocess.run(['bash', '-c', shell], env=env, capture_output=True, text=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('allow_published_ga applies only to prepare', result.stdout)
        env['ALLOW_PUBLISHED_GA'] = 'false'
        self.assertEqual(subprocess.run(['bash', '-c', shell], env=env, capture_output=True).returncode, 0)

    def test_recover_accepts_stopped_authority_with_retained_candidate(self):
        workflow = (ROOT / '.github/workflows/desktop-update-control.yml').read_text()
        section = workflow.split('      - name: Read and validate exact pre-state\n', 1)[1]
        shell = textwrap.dedent(section.split('        run: |\n', 1)[1].split('\n      - name:', 1)[0])
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            state = tmp / 'pre-state.json'
            state.write_text(json.dumps({'mode': 'stopped', 'revision': 14,
                                        'stable': {'version': '0.10.98'},
                                        'candidate': {'version': '0.10.100'}}))
            node = tmp / 'node'
            node.write_text('#!/bin/sh\nexit 0\n')
            node.chmod(0o755)
            env = dict(os.environ, PATH=str(tmp) + os.pathsep + os.environ['PATH'],
                       ACTION='recover', EXPECTED_MODE='stopped', EXPECTED_REVISION='14',
                       EXPECTED_STABLE_VERSION='0.10.98', GA='')
            result = subprocess.run(['bash', '-c', shell.replace('/tmp/pre-state.json', str(state))],
                                    env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            env['ACTION'] = 'prepare'
            self.assertNotEqual(subprocess.run(['bash', '-c', shell.replace('/tmp/pre-state.json', str(state))],
                                              env=env, capture_output=True).returncode, 0)

    def test_desktop_unpause_requires_published_release_and_authority_receipt(self):
        workflow = (ROOT / '.github/workflows/remove-desktop-upgrade-pause.yml').read_text()
        routes = (ROOT / 'scripts/remove-desktop-pause-routes.mjs').read_text()
        protocol = (ROOT / 'scripts/verify-controlled-desktop-update.mjs').read_text()
        self.assertIn(".isDraft == false", workflow)
        self.assertIn('desktop-update-receipt-${{ inputs.authority_publish_operation_id }}', workflow)
        self.assertIn(".action == \"publish\"", workflow)
        self.assertIn('node scripts/verify-upgrade-pause.mjs --desktop-only', workflow)
        self.assertLess(workflow.index('verify-upgrade-pause.mjs --desktop-only'),
                        workflow.index('remove-desktop-pause-routes.mjs'))
        self.assertIn('node scripts/verify-controlled-desktop-update.mjs', workflow)
        closed = workflow.split('      - name: Verify published packages and the still-closed Desktop boundary', 1)[1].split('      - name: Remove the five exact Desktop pause routes', 1)[0]
        self.assertIn('--desktop-only --legacy-only', closed)
        self.assertIn('VERIFY_DESKTOP_MANIFEST: /tmp/desktop-update-manifest.json', closed)
        self.assertIn('VERIFY_AUTHORITY_REVISION:', closed)
        self.assertIn('VERIFY_PAUSED_VERSION: ${{ inputs.paused_version || inputs.previous_version }}', closed)
        self.assertIn('node scripts/verify-controlled-desktop-update.mjs', closed)
        self.assertIn('nowledge-mem-upgrade-pause', routes)
        self.assertNotIn('wrangler delete', workflow)
        self.assertIn("control.status === 'allowed'", protocol)

    def test_direct_ga_keeps_all_artifacts_and_verifies_updater_without_deploy(self):
        workflow = (
            ROOT / ".github" / "workflows" / "release-desktop.yml"
        ).read_text()
        publish = workflow.split("\n  publish:\n", 1)[1]
        self.assertIn('Deprecated compatibility input', workflow)
        self.assertNotIn("update-latest-version.js", publish)
        self.assertNotIn("wrangler deploy", publish)
        self.assertIn("- build-linux-deb-appimage", publish)
        self.assertIn("RPM=\"$(find artifacts/linux-rpm -name '*.rpm' -print -quit)\"", publish)
        self.assertIn('node scripts/upload-package.cjs "$VERSION" linux     "${{ steps.paths.outputs.rpm }}"', publish)
        self.assertIn('"${{ steps.paths.outputs.rpm }}"', publish)
        self.assertIn('VERIFY_RELEASE_VERSION="$VERSION" VERIFY_SCOPE="$scope"', publish)
        self.assertIn("scope='latest,latest-redirect,direct,update'", publish)
        self.assertIn(
            'VERIFY_PLATFORMS="mac,mac-intel,win,linux,linux-deb,linux-rpm,linux-appimage"',
            publish,
        )
        self.assertIn("node ../scripts/verify-ga-delivery.mjs", publish)
        self.assertIn("uses: actions/checkout@v4", publish)

    def test_macos_arm64_builds_the_clis_serially(self):
        # The 7 GB hosted arm64 runner stalled for 246 minutes with the CLI
        # lane overlapped (run 38582266817); the 14 GB x86_64 runner and the
        # 16 GB self-hosted Mac mini overlap fine.
        workflow = (
            ROOT / ".github" / "workflows" / "release-desktop.yml"
        ).read_text()
        arm = workflow.split("\n  build-macos-arm64:\n", 1)[1].split("\n  build-macos-x86_64:\n", 1)[0]
        x86 = workflow.split("\n  build-macos-x86_64:\n", 1)[1].split("\n  build-windows:\n", 1)[0]
        job_env = arm.split("\n    env:\n", 1)[1].split("\n    steps:\n", 1)[0]
        line = next(l for l in job_env.splitlines() if l.strip().startswith("NMEM_DESKTOP_PARALLEL_CLI:"))
        expr = line.split(":", 1)[1].strip()
        for self_hosted, expected in (("true", "auto"), ("false", "0"), ("", "0")):
            self.assertEqual(github_expr(expr, {"needs.select-macos-runner.outputs.self_hosted": self_hosted}),
                             expected, self_hosted)
        self.assertNotIn("NMEM_DESKTOP_PARALLEL_CLI", x86)

    def test_macos_legs_follow_the_runner_selection(self):
        jobs = load_release_desktop()["jobs"]
        select = jobs["select-macos-runner"]
        self.assertEqual(select["runs-on"], "ubuntu-latest")
        self.assertEqual(set(select["outputs"]), {"arm64", "x86_64", "self_hosted"})
        run = next(s for s in select["steps"] if s.get("id") == "select")["run"]
        self.assertEqual(run.strip(), "node scripts/select-macos-runner.mjs")
        for job, output in (("build-macos-arm64", "arm64"), ("build-macos-x86_64", "x86_64")):
            with self.subTest(job=job):
                self.assertEqual(jobs[job]["needs"], ["meta", "select-macos-runner", "yield-nightly"])
                self.assertEqual(jobs[job]["runs-on"],
                                 f"${{{{ fromJSON(needs.select-macos-runner.outputs.{output}) }}}}")
                steps = jobs[job]["steps"]
                names = [s.get("name") for s in steps]
                # The signing keychain is removed last, whatever happened.
                self.assertEqual(names[-1], "Remove the signing keychain")
                self.assertEqual(steps[-1]["if"], "always()")
                self.assertIn('security delete-keychain "$KEYCHAIN"', steps[-1]["run"])
                imp = next(s for s in steps if s.get("name") == "Import code-signing certificate")
                self.assertLess(imp["run"].index('security delete-keychain "$KEYCHAIN"'),
                                imp["run"].index("security create-keychain"))
                # Developer ID G2 intermediate, pinned (run 39343118594).
                self.assertIn("F1:6C:D3:C5:4C:7F:83:CE:A4:BF:1A:3E:6A:08:19:C8:AA:A8:E4:A1:52:8F:D1:44:71:5F:35:06:43:D2:DF:3A",
                              imp["run"])
                self.assertLess(imp["run"].index("G2_SHA256="), imp["run"].index('security add-certificates -k "$KEYCHAIN" "$G2"'))
                self.assertNotIn("mapfile -t", imp["run"] + steps[-1]["run"], "/bin/bash 3.2 on a self-hosted Mac")
                init = next(s for s in steps if str(s.get("name", "")).startswith("Initialize Rust path dependencies"))
                self.assertIn("rm -rf upstream_forks/ladybug/extension/*/build", init["run"])
                bazel = next(s for s in steps if s.get("name") == "Set up Bazel")
                self.assertEqual(bazel["if"], "runner.environment != 'self-hosted'")
        sccache = next(s for s in jobs["build-macos-arm64"]["steps"] if s.get("id") == "setup_sccache")
        for env, os_name, expected in (("github-hosted", "macOS", True), ("self-hosted", "macOS", True),
                                       ("self-hosted", "Windows", False), ("github-hosted", "Windows", True)):
            self.assertEqual(github_expr(sccache["if"], {"runner.environment": env, "runner.os": os_name}),
                             expected, (env, os_name))
        x86_build = next(s for s in jobs["build-macos-x86_64"]["steps"]
                         if str(s.get("name", "")).startswith("Build (x86_64"))["run"]
        self.assertIn('if [[ "$(uname -m)" == arm64 ]]; then bazel_flag=; fi', x86_build)
        self.assertIn("bazel_flag=--bazel-public-binaries\n", x86_build)

    def test_rpm_is_bundled_from_the_deb_appimage_build(self):
        workflow = (
            ROOT / ".github" / "workflows" / "release-desktop.yml"
        ).read_text()
        self.assertNotIn("\n  build-linux-rpm:\n", workflow)
        self.assertNotIn("build-linux-rpm", workflow)
        linux = workflow.split("\n  build-linux-deb-appimage:\n", 1)[1].split(
            "\n  build-windows-vulkan:\n", 1
        )[0]
        self.assertEqual(linux.count("./scripts/build-rust-bundle.sh "), 1)
        self.assertIn(" rpm cpio\n", linux)
        core_upload = linux.index("          name: linux-deb-appimage\n")
        rpm_step = linux.index("      - name: Build, locate, and verify native .rpm (Tauri bundle)\n")
        rpm_upload = linux.index("          name: linux-rpm\n")
        self.assertLess(core_upload, rpm_step, "RPM must not delay or block DEB/AppImage")
        self.assertLess(rpm_step, rpm_upload)
        rpm = linux[rpm_step:]
        self.assertIn("pnpm run tauri bundle --bundles rpm", rpm)
        # The release pipeline, not the source ref, decides RPM compression:
        # a pre-#7113 source says gzip and timed out (v0.10.102-rc1).
        override = re.search(r"--config '([^']+)'", rpm.split("\n      - ", 1)[0])
        self.assertIsNotNone(override, "RPM bundling must force its compression")
        patch = json.loads(override.group(1))
        self.assertEqual(
            patch, {"bundle": {"linux": {"rpm": {"compression": {"type": "none", "level": None}}}}},
        )
        # Tauri applies --config as an RFC 7396 merge patch; RpmCompression
        # denies unknown fields, so the merged value must be exactly
        # {"type": "none"} over both an old (gzip) and a new (none) source.
        def merge(target, patch):
            if not isinstance(patch, dict):
                return patch
            target = dict(target) if isinstance(target, dict) else {}
            for key, value in patch.items():
                if value is None:
                    target.pop(key, None)
                else:
                    target[key] = merge(target.get(key), value)
            return target
        compression = patch["bundle"]["linux"]["rpm"]["compression"]
        for source in ({"type": "gzip", "level": 1}, {"type": "none"}):
            self.assertEqual(merge(source, compression), {"type": "none"})
        self.assertNotIn("tauri build", rpm, "RPM must reuse the DEB/AppImage build outputs")
        self.assertIn("continue-on-error: true", rpm.split("\n      - ", 1)[0])
        self.assertIn('./scripts/verify-linux-package.sh "$OUT"', rpm)
        self.assertLess(rpm.index("verify-linux-package.sh"), rpm.index('echo "rpm=$OUT"'))
        self.assertIn("if: steps.rpm.outcome == 'success'", rpm)
        self.assertIn("if: steps.rpm.outcome != 'success'", rpm)
        upload = workflow.split("\n  prerelease-upload-linux-rpm:\n", 1)[1].split("\n  prerelease-recap:\n", 1)[0]
        self.assertIn("needs: [meta, prerelease-prepare, build-linux-deb-appimage]", upload)
        self.assertIn("artifact_name: linux-rpm", upload)

    def test_optional_vulkan_attachments_never_replace_existing_assets(self):
        workflow = (
            ROOT / ".github" / "workflows" / "release-desktop.yml"
        ).read_text()
        for job, next_job in (("build-windows-vulkan", "build-linux-vulkan"),
                              ("build-linux-vulkan", "prerelease-prepare")):
            with self.subTest(job=job):
                section = workflow.split(f"\n  {job}:\n", 1)[1].split(
                    f"\n  {next_job}:\n", 1
                )[0]
                self.assertIn('node release-tools/scripts/upload-draft-release-assets.mjs "$TAG" "$REPO"', section)
                self.assertIn('path: release-tools', section)
                self.assertNotIn('gh release upload "$TAG"', section)
                self.assertIn("if: ${{ needs.meta.outputs.is_dry_run == 'true' || needs.meta.outputs.run_publish == 'true' }}", section)
                self.assertIn('|| gh release view "$TAG" -R "$REPO" >/dev/null', section)

    def test_core_ga_attachment_uses_draft_reconciliation(self):
        for name in ("promote-rc-to-ga.yml", "finish-ga-release.yml",
                     "release-desktop.yml"):
            with self.subTest(workflow=name):
                workflow = (ROOT / ".github" / "workflows" / name).read_text()
                self.assertIn('node scripts/upload-draft-release-assets.mjs "$TAG" "$REPO"',
                              workflow)
                self.assertIn('|| gh release view "$TAG" -R "$REPO" >/dev/null',
                              workflow)
                if name != "finish-ga-release.yml":
                    gate = workflow.split("\n  validate:\n" if name.startswith("promote") else "\n  meta:\n", 1)[1]
                    gate = gate.split("\n  promote-docker:\n" if name.startswith("promote") else "\n  build-macos-arm64:\n", 1)[0]
                    self.assertIn('node scripts/assert-fresh-r2-version.mjs', gate)
                    self.assertIn('gh release list -R', gate)

    def test_both_desktop_ga_producers_record_the_exact_source_rc(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            gh = root / "gh"
            gh.write_text(textwrap.dedent("""\
                #!/bin/sh
                [ "$1 $2" = "release create" ] || exit 1
                while [ "$#" -gt 0 ]; do
                  if [ "$1" = "--notes" ]; then
                    printf '%s' "$2"
                    exit
                  fi
                  shift
                done
                exit 2
                """))
            gh.chmod(0o755)
            node = root / "node"
            node.write_text("#!/bin/sh\nexit 0\n")
            node.chmod(0o755)
            for workflow, job in (
                ("promote-rc-to-ga.yml", "promote-desktop"),
                ("finish-ga-release.yml", "finish"),
            ):
                draft = step_script(job_section(workflow_text(workflow), job),
                                    "Create draft GA GitHub release")
                draft = re.sub(r"\$\{\{[^}]+\}\}", "fixture", draft)
                for rc in ("1.2.3-rc1", "1.2.3-rc2"):
                    with self.subTest(workflow=workflow, rc=rc):
                        env = dict(os.environ, PATH=str(root) + os.pathsep + os.environ["PATH"],
                                   GA="1.2.3", RC=rc)
                        result = subprocess.run(["bash", "-c", draft], env=env,
                                                capture_output=True, text=True, check=True)
                        self.assertEqual(
                            re.findall(r"<!-- nmem-desktop-promoted-from:v([^ ]+) -->", result.stdout),
                            [rc],
                        )

    def test_deferred_rpm_checks_source_and_ga_assets_before_r2(self):
        workflow = (ROOT / ".github" / "workflows" /
                    "promote-rpm-to-ga.yml").read_text()
        self.assertNotIn("mem-backbone", workflow)
        self.assertNotIn("--clobber", workflow)
        self.assertIn('source_digest="$(jq -r', workflow)
        self.assertIn('node scripts/rpm-ga-policy.mjs', workflow)
        self.assertLess(workflow.index('reconcile-rpm-release-asset.mjs --check-only'),
                        workflow.index('name: Reconcile RPM in Cloudflare R2'))
        self.assertIn('node scripts/reconcile-rpm-release-asset.mjs "v${GA}"', workflow)

    def test_pause_validation_accepts_a_future_withdrawn_version(self):
        script = step_script(workflow_text('install-desktop-upgrade-pause.yml'),
                             'Validate the withdrawal boundary')
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            gh = root / 'gh'
            gh.write_text('#!/bin/sh\nprintf \'[{"tag_name":"v1.4.0","draft":true,"prerelease":false}]\\n\'\n')
            gh.chmod(0o755)
            result = subprocess.run(['bash', '-c', script], cwd=root, text=True,
                                    capture_output=True, env={
                                        **os.environ, 'PATH': f'{root}:{os.environ["PATH"]}',
                                        'GA': '1.4.0', 'REPO': 'test/releases',
                                        'OPERATION_ID': '00000000-0000-4000-8000-000000000139',
                                        'GITHUB_ENV': str(root / 'env'),
                                    })
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_emergency_pause_stages_core_before_apt_and_unpause(self):
        promote = (ROOT / ".github" / "workflows" /
                   "promote-rc-to-ga.yml").read_text()
        self.assertIn("desktop_upgrade_pause_active:", promote)
        self.assertIn("node scripts/verify-upgrade-pause.mjs", promote)
        self.assertIn("node ../scripts/verify-upgrade-pause.mjs", promote)
        self.assertLess(
            promote.index('export VERIFY_PLATFORMS="mac,mac-intel,win,linux,linux-deb,linux-appimage"',
                          promote.index("node ../scripts/verify-upgrade-pause.mjs") - 200),
            promote.index("node ../scripts/verify-upgrade-pause.mjs"),
        )
        self.assertIn("node ../scripts/verify-ga-delivery.mjs --staged-while-paused", promote)
        self.assertEqual(promote.count("VERIFY_FALLBACK_VERSION:"), 2)
        self.assertIn('export VERIFY_FALLBACK_VERSION="${{ inputs.paused_stable_version }}"',
                      promote)
        self.assertIn(
            "if: ${{ !inputs.allow_newer_desktop_latest && !inputs.desktop_upgrade_pause_active }}",
            promote,
        )
        self.assertIn("APT: deferred to promote-apt-to-ga", promote)

        apt = (ROOT / ".github" / "workflows" /
               "promote-apt-to-ga.yml").read_text()
        self.assertIn("node scripts/verify-upgrade-pause.mjs --desktop-only", apt)
        self.assertIn("VERIFY_FALLBACK_VERSION: ${{ inputs.paused_stable_version }}", apt)
        self.assertIn("node scripts/verify-ga-delivery.mjs --apt-preflight", apt)
        self.assertIn("node scripts/update-apt-repo.cjs \"$GA\" \"$DEB\"", apt)
        self.assertIn("node scripts/publish-apt-landing.mjs", apt)
        self.assertIn("node scripts/verify-ga-delivery.mjs --apt-only", apt)
        self.assertLess(apt.index("--apt-preflight"),
                        apt.index("name: Publish the exact GA DEB to APT"))

        open_apt = (ROOT / ".github" / "workflows" /
                    "open-apt-pause-route.yml").read_text()
        self.assertIn("permissions:\n  # Draft Releases are hidden from read-only GITHUB_TOKENs.\n  contents: write", open_apt)
        self.assertIn("node scripts/verify-upgrade-pause.mjs", open_apt)
        self.assertIn("node scripts/open-apt-pause-route.mjs", open_apt)
        self.assertIn("node scripts/verify-upgrade-pause.mjs --desktop-only", open_apt)
        self.assertIn("node scripts/verify-ga-delivery.mjs --apt-preflight", open_apt)
        self.assertLess(open_apt.index("node scripts/verify-upgrade-pause.mjs"),
                        open_apt.index("node scripts/open-apt-pause-route.mjs"))
        self.assertIn("VERIFY_FALLBACK_VERSION: ${{ inputs.previous_version }}", open_apt)
        self.assertIn("permissions:\n  # Draft Releases are hidden from read-only GITHUB_TOKENs.\n  contents: write", apt)

        install_pause = (ROOT / ".github/workflows" /
                         "install-desktop-upgrade-pause.yml").read_text()
        self.assertNotIn('"0.10.102"', install_pause)
        self.assertNotIn('"0.10.101"', install_pause)
        self.assertNotIn('413349639', install_pause)
        self.assertIn('gh api --paginate --slurp', install_pause)
        self.assertIn('node scripts/prepare-desktop-pause.mjs', install_pause)
        self.assertLess(install_pause.index('prepare-desktop-pause.mjs'),
                        install_pause.index('npx wrangler deploy'))
        self.assertIn('--config .desktop-upgrade-pause.generated.json', install_pause)
        self.assertIn('--var "FALLBACK_VERSION:${PREVIOUS_VERSION}"', install_pause)
        self.assertIn('--var "FALLBACK_PUBLISHED_AT:${FALLBACK_PUBLISHED_AT}"', install_pause)
        self.assertIn("node scripts/verify-upgrade-pause.mjs", install_pause)
        self.assertIn('VERIFY_FALLBACK_PLAN: .desktop-pause-plan.json', install_pause)

        finish = (ROOT / ".github/workflows/finish-ga-release.yml").read_text()
        self.assertIn('export VERIFY_FALLBACK_VERSION="${{ inputs.paused_stable_version }}"',
                      finish)
        unpause = (ROOT / ".github/workflows/remove-desktop-upgrade-pause.yml").read_text()
        self.assertIn("VERIFY_FALLBACK_VERSION: ${{ inputs.fallback_version || inputs.previous_version }}", unpause)

    def test_apt_landing_is_published_and_verified_after_repository_metadata(self):
        workflows = {
            "promote-rc-to-ga.yml": "Verify download delivery",
            "promote-apt-to-ga.yml": "Verify exact APT delivery",
            "release-desktop.yml": "Verify download delivery",
            "repair-apt-pool.yml": "Verify apt/pool matches Packages manifest",
        }
        for name, verify_step in workflows.items():
            with self.subTest(workflow=name):
                workflow = workflow_text(name)
                update = workflow.index("update-apt-repo.cjs")
                landing = workflow.index("node scripts/publish-apt-landing.mjs", update)
                verify = workflow.index(verify_step, landing)
                self.assertLess(update, landing)
                self.assertLess(landing, verify)

        repair = workflow_text("repair-apt-landing.yml")
        self.assertIn("environment: release-publish", repair)
        self.assertIn("operation_id:", repair)
        self.assertIn("operation_id must be a lowercase UUID v4", repair)
        self.assertIn("node scripts/publish-apt-landing.mjs", repair)


    def test_release_docker_builds_gpu_images_on_rc_with_rc_scoped_tags(self):
        workflow = workflow_text("release-docker.yml")
        for variant in ("cuda", "vulkan"):
            with self.subTest(variant=variant):
                section = job_section(workflow, f"build-{variant}")
                # No GA-only gate: rc runs must produce the image GA re-tags.
                # push_latest may only choose the floating tag, never gate the job.
                self.assertNotIn("outputs.push_latest == 'true' ||", section)
                self.assertNotRegex(section, r"\n    if:")
                self.assertIn(f"      VARIANT: {variant}\n", section)
                self.assertIn("tags: ${{ steps.tags.outputs.list }}", section)
        script = step_script(job_section(workflow, "build-cuda"), "Resolve GPU image tags")
        # (version, push_latest, variant, expected tags). An rc always has
        # push_latest=false; an older out-of-band GA can too.
        cases = (
            ("0.10.80-rc1", "false", "cuda",
             "docker.io/nowledgelabs/mem:0.10.80-rc1-cuda"),
            ("0.10.80-rc1", "false", "vulkan",
             "docker.io/nowledgelabs/mem:0.10.80-rc1-vulkan"),
            ("0.10.79", "false", "cuda",
             "docker.io/nowledgelabs/mem:0.10.79-cuda"),
            ("0.10.80", "true", "cuda",
             "docker.io/nowledgelabs/mem:0.10.80-cuda,docker.io/nowledgelabs/mem:0.10-cuda"),
            ("0.10.80", "true", "vulkan",
             "docker.io/nowledgelabs/mem:0.10.80-vulkan,docker.io/nowledgelabs/mem:0.10-vulkan"),
        )
        for version, push_latest, variant, expected in cases:
            with self.subTest(version=version, variant=variant), tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "out"
                env = dict(os.environ, IMAGE="docker.io/nowledgelabs/mem", V=version,
                           PUSH_LATEST=push_latest, VARIANT=variant,
                           GITHUB_OUTPUT=str(output))
                result = subprocess.run(["bash", "-c", script], env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(output.read_text(), f"list={expected}\n")
                self.assertNotIn("latest", expected)

    def test_release_docker_meta_classifies_prereleases(self):
        meta = job_section(workflow_text("release-docker.yml"), "meta")
        script = meta.split("      - id: v\n        run: |\n", 1)[1]
        script = textwrap.dedent(script.split("\n\n", 1)[0]) + "\n"
        script = (script.replace("${{ github.event_name }}", "push")
                        .replace("${{ inputs.tag }}", "")
                        .replace("${{ inputs.latest }}", "")
                        .replace("${{ inputs.cpu_only }}", ""))
        for ref, prerelease, latest in (("v0.10.80-rc1", "true", "false"),
                                        ("v0.10.80", "false", "true")):
            with self.subTest(ref=ref), tempfile.TemporaryDirectory() as tmp:
                output = Path(tmp) / "out"
                env = dict(os.environ, GITHUB_REF_NAME=ref, GITHUB_OUTPUT=str(output))
                result = subprocess.run(["bash", "-c", script], env=env,
                                        capture_output=True, text=True)
                self.assertEqual(result.returncode, 0, result.stderr)
                values = dict(line.split("=", 1) for line in output.read_text().splitlines())
                self.assertEqual(values["is_prerelease"], prerelease)
                self.assertEqual(values["push_latest"], latest)

    def run_gpu_retag(self, registry, retag_digest=None, variant="cuda", source="retag",
                      move_floating="true", unsigned=False):
        section = job_section(workflow_text("promote-gpu-variant.yml"), "retag")
        script = step_script(section, "Re-tag rc GPU image to GA")
        _, state, log, env = fake_tools(self, registry)
        env.update(IMAGE="docker.io/nowledgelabs/mem", RC="0.10.80-rc2", GA="0.10.80",
                   VARIANT=variant, SOURCE=source, MOVE_FLOATING=move_floating,
                   SIGNER=SIGNER_RE)
        if retag_digest:
            env["FAKE_RETAG_DIGEST"] = retag_digest
        if unsigned:
            env["FAKE_COSIGN_FAIL"] = "1"
        result = subprocess.run(["bash", "-c", script], env=env,
                                capture_output=True, text=True)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return result, json.loads(state.read_text()), calls

    def test_gpu_promotion_retags_exact_rc_digest(self):
        rc = {"docker.io/nowledgelabs/mem:0.10.80-rc2-cuda": "sha256:rc"}
        result, registry, calls = self.run_gpu_retag(rc)
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(registry["docker.io/nowledgelabs/mem:0.10.80-cuda"], "sha256:rc")
        self.assertEqual(registry["docker.io/nowledgelabs/mem:0.10-cuda"], "sha256:rc")
        self.assertFalse(any("latest" in tag for tag in registry))
        creates = [c for c in calls if c[0] == "buildx" and c[2] == "create"]
        self.assertEqual(len(creates), 1)
        self.assertEqual(creates[0][-1], "docker.io/nowledgelabs/mem@sha256:rc")

    def test_gpu_promotion_fails_closed_without_rc_image(self):
        result, registry, calls = self.run_gpu_retag({})
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("gpu_source=build", result.stdout)
        self.assertEqual([c for c in calls if c[0] == "buildx" and c[2] == "create"], [])
        self.assertEqual(registry, {})

    def test_gpu_promotion_rejects_digest_drift_and_bad_inputs(self):
        rc = {"docker.io/nowledgelabs/mem:0.10.80-rc2-vulkan": "sha256:rc"}
        result, _, _ = self.run_gpu_retag(rc, retag_digest="sha256:other", variant="vulkan")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("!= rc digest", result.stdout)
        for variant, source in (("rocm", "retag"), ("cuda", "rebuild")):
            with self.subTest(variant=variant, source=source):
                result, _, calls = self.run_gpu_retag(rc, variant=variant, source=source)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(calls, [])

    def test_gpu_rebuild_is_an_explicit_fallback(self):
        variant = workflow_text("promote-gpu-variant.yml")
        self.assertIn("    if: ${{ inputs.source != 'build' }}\n",
                      job_section(variant, "retag"))
        build = job_section(variant, "build")
        self.assertIn("    if: ${{ inputs.source == 'build' }}\n", build)
        self.assertIn("uses: docker/build-push-action@v6", build)
        self.assertNotIn("docker/build-push-action", job_section(variant, "retag"))
        self.assertIn("        default: retag\n", variant)

        promote = workflow_text("promote-rc-to-ga.yml")
        self.assertIn("      gpu_source:\n", promote)
        self.assertRegex(promote, r"gpu_source:\n(?:        .*\n)*?        default: retag\n")
        for job in ("promote-cuda", "promote-vulkan"):
            with self.subTest(job=job):
                self.assertIn("      source: ${{ inputs.gpu_source }}\n",
                              job_section(promote, job))

    def test_gpu_promotion_verifies_signature_before_retag(self):
        rc = {"docker.io/nowledgelabs/mem:0.10.80-rc2-cuda": "sha256:rc"}
        result, registry, calls = self.run_gpu_retag(rc, unsigned=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("no valid release signature", result.stdout)
        self.assertEqual([c for c in calls if c[0] == "buildx" and c[2] == "create"], [])
        self.assertEqual(registry, rc)
        result, _, calls = self.run_gpu_retag(rc)
        verify = [c for c in calls if c[0] == "cosign"]
        self.assertEqual(verify[0][1:3], ["verify", "docker.io/nowledgelabs/mem@sha256:rc"])
        self.assertIn(f"--certificate-identity-regexp={SIGNER_RE}", verify[0])

    def test_gpu_promotion_moves_floating_tag_only_when_allowed(self):
        rc = {"docker.io/nowledgelabs/mem:0.10.80-rc2-vulkan": "sha256:rc"}
        result, registry, _ = self.run_gpu_retag(rc, variant="vulkan", move_floating="false")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(registry["docker.io/nowledgelabs/mem:0.10.80-vulkan"], "sha256:rc")
        self.assertNotIn("docker.io/nowledgelabs/mem:0.10-vulkan", registry)

    def run_cpu_publish_tags(self, workflow, push_latest, version):
        section = job_section(workflow_text(workflow), "publish")
        script = section.split("      - id: tags\n        run: |\n", 1)[1]
        script = textwrap.dedent(script.split("\n\n", 1)[0]) + "\n"
        script = (script.replace("${{ needs.meta.outputs.version }}", version)
                        .replace("${{ needs.meta.outputs.push_latest }}", push_latest))
        with tempfile.TemporaryDirectory() as tmp:
            output = Path(tmp) / "out"
            env = dict(os.environ, IMAGE="docker.io/nowledgelabs/x", GITHUB_OUTPUT=str(output))
            result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
            self.assertEqual(result.returncode, 0, result.stderr)
            return dict(line.split("=", 1) for line in output.read_text().splitlines())

    def test_rc_build_never_moves_floating_cpu_tags(self):
        for workflow in ("release-docker.yml", "release-docker-updater.yml"):
            for version, push_latest, minor, latest in (
                    ("0.10.80-rc1", "false", "", ""),
                    ("0.10.79", "false", "", ""),
                    ("0.10.80", "true", "docker.io/nowledgelabs/x:0.10",
                     "docker.io/nowledgelabs/x:latest")):
                with self.subTest(workflow=workflow, version=version):
                    tags = self.run_cpu_publish_tags(workflow, push_latest, version)
                    self.assertEqual(tags["primary"], f"docker.io/nowledgelabs/x:{version}")
                    self.assertEqual(tags["minor"], minor)
                    self.assertEqual(tags["latest"], latest)
            manifest = job_section(workflow_text(workflow), "publish")
            self.assertIn('if [[ -n "${{ steps.tags.outputs.minor }}" ]]; then', manifest)

    def run_cpu_promote(self, registry, push_latest, unsigned=False):
        section = job_section(workflow_text("promote-rc-to-ga.yml"), "promote-docker")
        script = section.split("run: &promote_cpu_image |\n", 1)[1]
        lines = []
        for line in script.splitlines():
            if line.strip() and not line.startswith("          "):
                break
            lines.append(line)
        script = textwrap.dedent("\n".join(lines)) + "\n"
        self.assertIn("run: *promote_cpu_image", section)
        _, state, log, env = fake_tools(self, registry)
        env.update(REPO="docker.io/nowledgelabs/mem", RC="0.10.80-rc2", GA="0.10.80",
                   PUSH_LATEST=push_latest, SIGNER=SIGNER_RE)
        if unsigned:
            env["FAKE_COSIGN_FAIL"] = "1"
        result = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
        calls = [json.loads(line) for line in log.read_text().splitlines()]
        return result, json.loads(state.read_text()), calls

    def test_cpu_promotion_moves_floating_tags_and_requires_signature(self):
        rc = {"docker.io/nowledgelabs/mem:0.10.80-rc2": "sha256:rc"}
        result, registry, _ = self.run_cpu_promote(dict(rc), "true")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        for tag in ("0.10.80", "0.10", "latest"):
            self.assertEqual(registry[f"docker.io/nowledgelabs/mem:{tag}"], "sha256:rc", tag)
        result, registry, _ = self.run_cpu_promote(dict(rc), "false")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        self.assertEqual(registry["docker.io/nowledgelabs/mem:0.10.80"], "sha256:rc")
        self.assertNotIn("docker.io/nowledgelabs/mem:0.10", registry)
        self.assertNotIn("docker.io/nowledgelabs/mem:latest", registry)
        result, registry, calls = self.run_cpu_promote(dict(rc), "true", unsigned=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(registry, rc)
        self.assertEqual([c for c in calls if c[0] == "buildx" and c[2] == "create"], [])
        result, _, _ = self.run_cpu_promote({}, "true")
        self.assertNotEqual(result.returncode, 0)

    def test_docker_rust_builds_pass_compile_cache_only_as_buildkit_secrets(self):
        ids = ("sccache_bucket=nowledge-mem-sccache",
               "sccache_endpoint=https://${{ secrets.CLOUDFLARE_ACCOUNT_ID }}.r2.cloudflarestorage.com",
               "sccache_access_key_id=${{ secrets.SCCACHE_R2_ACCESS_KEY_ID }}",
               "sccache_secret_access_key=${{ secrets.SCCACHE_R2_SECRET_ACCESS_KEY }}")

        def build_step(section):
            return section.split("uses: docker/build-push-action@v6\n", 1)[1]

        def build_args(step):
            block = step.split("          build-args: |\n", 1)[1]
            return re.split(r"\n {10}(?! )", block, 1)[0]

        docker = workflow_text("release-docker.yml")
        amd64 = build_step(job_section(docker, "build-amd64"))
        self.assertIn("          secrets: &sccache_secrets |\n", amd64)
        for line in ids:
            self.assertIn(f"            {line}\n", amd64)
        sections = {job: build_step(job_section(docker, job))
                    for job in ("build-amd64", "build-arm64", "build-cuda", "build-vulkan")}
        rebuild = build_step(job_section(workflow_text("promote-gpu-variant.yml"), "build"))
        for line in ids:
            self.assertIn(f"            {line}\n", rebuild)
        sections["promote-gpu-variant/build"] = rebuild
        for job, step in sections.items():
            with self.subTest(job=job):
                if job not in ("build-amd64", "promote-gpu-variant/build"):
                    self.assertIn("          secrets: *sccache_secrets\n", step)
                # Build args are recorded in the mode=max provenance attestation;
                # credentials must never travel that way.
                args = build_args(step)
                self.assertNotIn("secrets.", args)
                self.assertNotIn("sccache", args.lower())
                self.assertIn("provenance: mode=max", step)
                self.assertIn("sbom: true", step)

    def test_gpu_images_are_signed_where_they_are_built(self):
        docker = workflow_text("release-docker.yml")
        for variant in ("cuda", "vulkan"):
            with self.subTest(variant=variant):
                section = job_section(docker, f"build-{variant}")
                self.assertIn('cosign sign --yes "${IMAGE}@${DIGEST}"', section)
                self.assertIn("DIGEST: ${{ steps.build.outputs.digest }}", section)
        build = job_section(workflow_text("promote-gpu-variant.yml"), "build")
        self.assertIn('cosign sign --yes "${IMAGE}@${DIGEST}"', build)
        promote = workflow_text("promote-rc-to-ga.yml")
        for job in ("promote-cuda", "promote-vulkan"):
            self.assertIn("      move_floating: ${{ inputs.push_latest }}\n", job_section(promote, job))



# ---------------------------------------------------------------------------
# Nightly release-shape build (nowledge-co/mem#7108, W5)
# ---------------------------------------------------------------------------

NIGHTLY_SHA = "0123456789abcdef0123456789abcdef01234567"
CPU_BUILD_JOBS = ("build-macos-arm64", "build-macos-x86_64", "build-windows",
                  "build-linux-deb-appimage")
CPU_ARTIFACTS = ("macos-arm64", "macos-x86_64", "windows-x86_64",
                 "linux-deb-appimage", "linux-rpm")
# Anything that writes outside the run: GH Releases, R2, APT, Worker routes,
# tags, cache purges. Issue comments are the nightly's one intended effect.
SIDE_EFFECT_MARKERS = ("gh release create", "gh release upload", "gh release edit",
                       "upload-draft-release-assets", "upload-package", "update-apt-repo",
                       "publish-apt-landing",
                       "purge_cache", "git push", "git tag", "wrangler")

# Fake `gh` for the meta scripts. Logs every call; serves a commit lookup, a
# raw package.json, and `run list`.
FAKE_GH = r"""#!/usr/bin/env python3
import json, os, sys
with open(os.environ["FAKE_GH_LOG"], "a") as log:
    log.write(json.dumps({"args": sys.argv[1:], "token": os.environ.get("GH_TOKEN", "")}) + "\n")
args = sys.argv[1:]
if os.environ.get("FAKE_GH_FAIL") == "1":
    sys.exit(1)
if args[:1] == ["api"] and "/commits/" in args[-3 if "--jq" in args else -1]:
    print(os.environ.get("FAKE_GH_SHA", ""))
elif args[:1] == ["api"] and "/contents/nowledge-graph/package.json" in args[-1]:
    print(json.dumps({"name": "nowledge-graph", "version": os.environ.get("FAKE_GH_PKG", "")}))
elif args[:2] == ["run", "list"]:
    print(os.environ.get("FAKE_GH_RUNS", "[]"))
elif args[:2] == ["issue", "list"]:
    print(os.environ.get("FAKE_GH_ISSUES", "[]"))
elif args[:1] == ["issue"] or args[:2] == ["workflow", "run"]:
    pass
else:
    sys.exit(f"unexpected gh call: {args}")
"""


def load_release_desktop():
    import yaml  # PyYAML ships with the hosted Ubuntu images.
    return yaml.safe_load(workflow_text("release-desktop.yml"))


def github_expr(expression, context):
    """Evaluate the subset of GitHub expression syntax used by `if:` and
    `concurrency.group` in release-desktop.yml. Unknown names raise so a new
    condition cannot pass these tests unexamined."""
    expr = expression.strip()
    if expr.startswith("${{") and expr.endswith("}}"):
        expr = expr[3:-2]
    out, i = [], 0
    token = re.compile(r"\s+|'[^']*'|&&|\|\||==|!=|!|\(|\)|,|[A-Za-z_][A-Za-z0-9_.-]*")
    while i < len(expr):
        m = token.match(expr, i)
        if not m:
            raise AssertionError(f"unsupported expression syntax: {expression!r}")
        t = m.group(0)
        i = m.end()
        if t.isspace() or t in ("(", ")", ",", "==", "!="):
            out.append(t)
        elif t.startswith("'"):
            out.append(repr(t[1:-1]))
        elif t == "&&":
            out.append(" and ")
        elif t == "||":
            out.append(" or ")
        elif t == "!":
            out.append(" not ")
        elif t in ("always", "success", "format"):
            out.append(f"_{t}")
        elif t in ("true", "false"):
            out.append(str(t == "true"))
        else:
            if t not in context:
                raise AssertionError(f"unmodelled context {t!r} in {expression!r}")
            out.append(repr(context[t]))
    return eval("".join(out), {"__builtins__": {}}, {
        "_always": lambda: True, "_success": lambda: True,
        "_format": lambda fmt, *args: fmt.format(*args),
    })


def meta_context(outputs, extra=None):
    context = {
        "needs.meta.outputs.retain_nightly_artifacts": "false",
        "needs.meta.outputs.source_sha_short": "",
    }
    context.update({f"needs.meta.outputs.{k}": v for k, v in outputs.items()})
    context.update({f"steps.resolve.outputs.{k}": v for k, v in outputs.items()})
    context.update({
        "steps.rpm.outcome": "success",
        "steps.setup_sccache.outcome": "success",
        "steps.desktop_dependency.outputs.sha": NIGHTLY_SHA,
        "steps.desktop_dependency.outputs.mode": "gitlink",
        "env.RUSTC_WRAPPER": "sccache",
        "env.CLOUDFLARE_ZONE_ID": "zone", "env.CLOUDFLARE_API_TOKEN": "token",
        "inputs.allow_newer_desktop_latest": False,
        "inputs.retain_nightly_artifacts": False,
        "inputs.windows_runner_probe": False,
        "inputs.windows_cache_benchmark": False,
        "inputs.windows_only": False,
        "github.ref": "refs/heads/main",
    })
    context.update(extra or {})
    return context


class ReleaseDesktopNightlyContractTest(unittest.TestCase):
    def setUp(self):
        self.workflow = load_release_desktop()
        self.jobs = self.workflow["jobs"]
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        gh = self.tmp / "bin" / "gh"
        gh.parent.mkdir()
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.log = self.tmp / "gh.log"

    def step(self, job, step_id=None, name=None):
        for step in self.jobs[job]["steps"]:
            if (step_id and step.get("id") == step_id) or (name and step.get("name") == name):
                return step
        raise AssertionError(f"{job}: no step {step_id or name}")

    def run_script(self, script, env):
        self.log.write_text("")
        output, summary = self.tmp / "output", self.tmp / "summary"
        for f in (output, summary):
            f.write_text("")
        result = subprocess.run(
            ["bash", "-e", "-c", script], capture_output=True, text=True, check=False,
            env={"PATH": str(self.tmp / "bin") + os.pathsep + os.environ["PATH"],
                 "FAKE_GH_LOG": str(self.log), "GITHUB_OUTPUT": str(output),
                 "GITHUB_STEP_SUMMARY": str(summary), **env},
        )
        values = dict(line.split("=", 1) for line in output.read_text().splitlines() if "=" in line)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        return result, values, calls, summary.read_text()

    def resolve(self, event, **env):
        base = {"EVENT_NAME": event, "DISPATCH_TAG": "", "DISPATCH_PUBLISH": "",
                "DISPATCH_VULKAN": "", "DISPATCH_SOURCE_REF": "", "PAYLOAD_REF": "",
                "PAYLOAD_VERSION": "", "PUSH_REF": "main", "MEM_REPO_TOKEN": "mem-token",
                "FAKE_GH_SHA": NIGHTLY_SHA, "FAKE_GH_PKG": "0.10.102"}
        base.update(env)
        return self.run_script(self.step("meta", step_id="resolve")["run"], base)

    def test_release_paths_resolve_exactly_as_before(self):
        keys = ("version", "source_ref", "is_dry_run", "run_publish", "run_vulkan", "is_nightly")
        cases = (
            ("push", {"PUSH_REF": "v0.10.102-rc1"},
             ("0.10.102-rc1", "v0.10.102-rc1", "true", "false", "false", "false")),
            ("workflow_dispatch", {"DISPATCH_TAG": "0.10.102", "DISPATCH_PUBLISH": "true",
                                   "DISPATCH_VULKAN": "false"},
             ("0.10.102", "v0.10.102", "false", "true", "false", "false")),
            ("workflow_dispatch", {"DISPATCH_TAG": "0.10.102", "DISPATCH_PUBLISH": "false",
                                   "DISPATCH_VULKAN": "true"},
             ("0.10.102", "v0.10.102", "false", "false", "true", "false")),
            ("workflow_dispatch", {"DISPATCH_TAG": "0.10.102-ci1", "DISPATCH_PUBLISH": "true",
                                   "DISPATCH_VULKAN": "true"},
             ("0.10.102-ci1", "v0.10.102-ci1", "true", "false", "true", "false")),
            ("repository_dispatch", {"PAYLOAD_REF": "v0.10.102-rc2", "PAYLOAD_VERSION": "0.10.102-rc2"},
             ("0.10.102-rc2", "v0.10.102-rc2", "true", "false", "false", "false")),
            ("repository_dispatch", {"PAYLOAD_REF": "v0.10.102", "PAYLOAD_VERSION": "0.10.102"},
             ("0.10.102", "v0.10.102", "false", "true", "false", "false")),
        )
        for event, env, expected in cases:
            with self.subTest(event=event, env=env):
                result, values, calls, _ = self.resolve(event, **env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(tuple(values.get(k) for k in keys), expected)
                self.assertEqual(calls, [], "A release must not resolve its source through the API")
        result, values, _, _ = self.resolve("workflow_dispatch", DISPATCH_TAG="0.10.102",
                                            DISPATCH_PUBLISH="true", DISPATCH_SOURCE_REF="main")
        self.assertNotEqual(result.returncode, 0, "source_ref must never redirect a release build")
        self.assertIn("only accepted with tag=nightly", result.stdout + result.stderr)
        self.assertEqual(values, {})

    def test_desktop_builds_stamp_the_rc_version_from_the_exact_source_tag(self):
        for release in ("0.10.102-rc1", "0.10.102-rc2", "0.10.102-rc10"):
            result, values, _, _ = self.resolve(
                "repository_dispatch", PAYLOAD_REF=f"v{release}", PAYLOAD_VERSION=release,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(values["rc_version"], release)
        result, values, _, _ = self.resolve(
            "repository_dispatch", PAYLOAD_REF="v0.10.102-rc1", PAYLOAD_VERSION="0.10.102-rc2",
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(values, {})
        for release in ("0.10.102", "0.10.102-beta1", "0.10.102-ci1"):
            result, values, _, _ = self.resolve("push", PUSH_REF=f"v{release}")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(values["rc_version"], "")
        for job, step in (
            ("build-macos-arm64", "Build (arm64, rust backend, signed, notarized)"),
            ("build-macos-x86_64", "Build (x86_64, rust backend, signed, notarized)"),
            ("build-windows", "Build Tauri (NSIS)"),
            ("build-windows-vulkan", "Build Tauri (NSIS)"),
            ("build-linux-deb-appimage", "Build .deb + .AppImage (Tauri native)"),
            ("build-linux-vulkan", "Build .deb + .AppImage (Tauri native)"),
        ):
            with self.subTest(job=job):
                self.assertEqual(self.jobs[job]["env"]["NMEM_DESKTOP_RC_VERSION"],
                                 "${{ needs.meta.outputs.rc_version }}")
                self.assertNotIn("NMEM_DESKTOP_RC_VERSION", self.step(job, name=step).get("env", {}))

    def test_nightly_pins_one_commit_and_never_publishes(self):
        for event, env, ref in (
            ("workflow_dispatch", {"DISPATCH_TAG": "nightly"}, "main"),
            ("workflow_dispatch", {"DISPATCH_TAG": "nightly", "DISPATCH_SOURCE_REF": "feat/x",
                                   "DISPATCH_PUBLISH": "true", "DISPATCH_VULKAN": "true"}, "feat/x"),
        ):
            with self.subTest(event=event, env=env):
                result, values, calls, summary = self.resolve(event, **env)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertRegex(values["version"], r"^0\.10\.102-nightly\.\d{8}$")
                self.assertEqual(values["version"].split("-", 1)[0], "0.10.102",
                                 "The package.json version check compares the part before '-'")
                self.assertEqual(values["source_ref"], NIGHTLY_SHA)
                self.assertEqual((values["is_dry_run"], values["run_publish"], values["run_vulkan"],
                                  values["is_nightly"]), ("false", "false", "false", "true"))
                self.assertTrue(all(c["token"] == "mem-token" for c in calls), calls)
                self.assertEqual(calls[0]["args"][:2], ["api", f"repos/nowledge-co/mem/commits/{ref}"])
                self.assertIn(f"package.json?ref={NIGHTLY_SHA}", calls[1]["args"][-1])
                self.assertIn(NIGHTLY_SHA, summary)
        for env in ({"FAKE_GH_SHA": "not-a-sha"}, {"FAKE_GH_PKG": "0.10"}, {"FAKE_GH_FAIL": "1"}):
            with self.subTest(failure=env):
                result, values, _, _ = self.resolve("workflow_dispatch", DISPATCH_TAG="nightly", **env)
                self.assertNotEqual(result.returncode, 0)
                self.assertEqual(values, {})

    def side_effect_reachable(self, outputs, extra=None):
        context = meta_context(outputs, extra)
        reachable = []
        for name, job in self.jobs.items():
            job_if = job.get("if")
            if job_if is not None and not github_expr(str(job_if), context):
                continue
            if job.get("environment") or "upload-prerelease-desktop-artifact" in job.get("uses", ""):
                reachable.append(name)
                continue
            for step in job.get("steps", []):
                text = step.get("run", "")
                if not any(marker in text for marker in SIDE_EFFECT_MARKERS):
                    continue
                if step.get("if") is None or github_expr(str(step["if"]), context):
                    reachable.append(f"{name}: {step.get('name')}")
        return reachable

    def test_nightly_outputs_reach_no_publishing_job_or_step(self):
        nightly = {"version": "0.10.102-nightly.20261014", "is_dry_run": "false",
                   "run_publish": "false", "run_vulkan": "false", "is_nightly": "true"}
        self.assertEqual(self.side_effect_reachable(
            nightly, {"github.event_name": "workflow_dispatch", "inputs.tag": "nightly"}), [])
        # The evaluator is not vacuous: the release shapes do reach their writers.
        push = {"github.event_name": "push", "inputs.tag": None}
        rc = dict(nightly, version="0.10.102-rc1", is_dry_run="true", is_nightly="false")
        self.assertIn("prerelease-prepare: Create draft pre-release GH Release",
                      self.side_effect_reachable(rc, push))
        self.assertIn("prerelease-upload-macos-arm64", self.side_effect_reachable(rc, push))
        ga = dict(nightly, version="0.10.102", run_publish="true", is_nightly="false")
        self.assertIn("publish", self.side_effect_reachable(ga, push))
        vulkan_rc = dict(rc, run_vulkan="true")
        self.assertIn("build-linux-vulkan: Attach -vulkan bundles to GH Release (manual download only)",
                      self.side_effect_reachable(vulkan_rc, push))

    def test_nightly_uploads_no_binaries_and_builds_every_default_platform(self):
        for is_nightly, expect_upload in (("true", False), ("false", True)):
            context = meta_context({"is_nightly": is_nightly, "is_dry_run": "false",
                                    "run_publish": "false", "run_vulkan": "false"})
            for job in CPU_BUILD_JOBS:
                with self.subTest(is_nightly=is_nightly, job=job):
                    self.assertTrue(github_expr(self.jobs[job].get("if", "true"), context),
                                    "Default platform builds run without windows_only")
                    expected_needs = {"build-windows": ["meta", "select-windows-runner"],
                                      "build-macos-arm64": ["meta", "select-macos-runner", "yield-nightly"],
                                      "build-macos-x86_64": ["meta", "select-macos-runner", "yield-nightly"]}.get(job, "meta")
                    self.assertEqual(self.jobs[job]["needs"], expected_needs)
                    uploads = [s for s in self.jobs[job]["steps"]
                               if str(s.get("uses", "")).startswith("actions/upload-artifact")
                               and s["with"]["name"] in CPU_ARTIFACTS]
                    self.assertTrue(uploads)
                    for upload in uploads:
                        self.assertEqual(github_expr(upload.get("if", "true"), context), expect_upload,
                                         upload["with"]["name"])
        self.assertEqual(set(self.jobs["nightly-report"]["needs"]), {"meta", *CPU_BUILD_JOBS})

    def test_self_hosted_python_uses_preinstalled_runtime_without_system_installer(self):
        setup = self.step("build-windows", name="Set up Desktop build Python")
        # Both HawDB modes need Python 3.11+ (tomllib) for the Desktop payload.
        for runner, mode, expected in (("self-hosted", "gitlink", False),
                                       ("github-hosted", "gitlink", True),
                                       ("github-hosted", "registry", True),
                                       ("github-hosted", "", False)):
            self.assertEqual(github_expr(setup["if"], {"runner.environment": runner,
                              "steps.desktop_dependency.outputs.mode": mode}), expected)
        configure = self.step("build-windows", name="Configure isolated self-hosted Windows build")
        self.assertIn("sys.version_info[:2] == (3, 12)", configure["run"])
        rust = next(step for step in self.jobs["build-windows"]["steps"]
                    if str(step.get("uses", "")).startswith("wey-gu/mem-releases/.github/actions/setup-source-rust@"))
        self.assertNotIn("if", rust, "Self-hosted builds also need the checked-out source compiler")
        self.assertNotIn("$env:RUSTUP_TOOLCHAIN =", configure["run"])

    def test_self_hosted_pnpm_store_survives_action_setup_and_checkout(self):
        steps = self.jobs["build-windows"]["steps"]
        configure = self.step("build-windows", name="Configure isolated self-hosted Windows build")
        self.assertEqual(configure["if"], "runner.environment == 'self-hosted'")
        self.assertIn("$env:NMEM_PNPM_STORE_DIR = Join-Path $env:USERPROFILE 'ci-cache\\pnpm-store'", configure["run"])
        self.assertIn("'NMEM_PNPM_STORE_DIR'", configure["run"])
        setup = next(step for step in steps if step.get("uses") == "pnpm/action-setup@v4")
        self.assertLess(steps.index(configure), steps.index(setup))
        install = self.step("build-windows", name="Install pnpm deps")
        self.assertIn("--prefer-offline", install["run"])
        self.assertIn("$installArgs += @('--store-dir', $env:NMEM_PNPM_STORE_DIR)", install["run"])

    def test_windows_miss_parser_reads_real_colored_and_unpunctuated_events(self):
        diag = self.tmp / "sccache-diag"
        diag.mkdir()
        prefix = "[2026-10-14T11:35:38.081Z DEBUG sccache::compiler::compiler] [fixture]: "
        esc = "\x1b"
        colored = prefix.replace("[2026", esc + "[90m[" + esc + "[0m2026").replace(
            "DEBUG", esc + "[34mDEBUG" + esc + "[0m")
        (diag / "daemon.log").write_text(colored + "Hash key: " + "a" * 64 + "\n" +
                                         colored + "Cache miss in 0.007 s\n" +
                                         prefix + "Cache hit in 0.001 s.\n")
        result, _, _, _ = self.run_script(self.step("build-windows", name="Collect sccache miss diagnostics (Windows)")["run"],
                                          {"RUNNER_TEMP": str(self.tmp), "CARGO_TARGET_DIR": "",
                                           "SCCACHE_DIAGNOSTIC_LOG": ""})
        self.assertEqual(result.returncode, 0, result.stderr)
        rows = [line.split() for line in (diag / "out/events.txt").read_text().splitlines()]
        self.assertEqual([row[2] for row in rows], ["key", "miss", "hit"])
        self.assertEqual(rows[0][3], "a" * 64)

    def test_shared_windows_miss_diagnostics_never_reset_or_upload_shared_logs(self):
        start = self.step("build-windows", name="Start sccache daemon with debug logging (Windows miss diagnostics)")
        self.assertIn("runner.environment != 'self-hosted'", start["if"])
        prepare = self.step("build-windows", name="Prepare shared sccache diagnostics without restarting (Windows)")
        self.assertEqual(prepare["if"], "runner.environment == 'self-hosted'")
        self.assertNotIn("stop-server", prepare["run"])
        helper = (ROOT / "scripts/windows-runner/Prepare-CacheDiagnostics.ps1").read_text()
        self.assertNotIn("stop-server", helper)
        self.assertIn("SCCACHE_DIAGNOSTIC_OFFSET", helper)
        collect = self.step("build-windows", name="Collect sccache miss diagnostics (Windows)")
        self.assertNotIn("runner.environment != 'self-hosted'", collect["if"])
        self.assertIn("${CARGO_TARGET_DIR:-}", collect["run"])
        self.assertIn("${SCCACHE_DIAGNOSTIC_OFFSET:-0}", collect["run"])
        upload = self.step("build-windows", name="Upload sccache miss diagnostics (Windows)")
        self.assertIn("runner.environment != 'self-hosted'", upload["if"])

    def test_windows_only_build_is_nightly_and_has_no_publishers(self):
        result, outputs, _, _ = self.resolve("workflow_dispatch", DISPATCH_TAG="nightly",
                                             WINDOWS_ONLY="true", DISPATCH_SOURCE_REF=NIGHTLY_SHA)
        self.assertEqual(result.returncode, 0, result.stderr)
        extra = {"github.event_name": "workflow_dispatch", "inputs.tag": "nightly",
                 "inputs.windows_only": True}
        self.assertEqual(self.side_effect_reachable(outputs, extra), [])
        context = meta_context(outputs, extra)
        for job in CPU_BUILD_JOBS:
            self.assertEqual(github_expr(self.jobs[job].get("if", "true"), context),
                             job == "build-windows", job)
        self.assertFalse(github_expr(self.jobs["nightly-report"]["if"], context))
        self.assertEqual(outputs["source_ref"], NIGHTLY_SHA)
        for event, tag in (("workflow_dispatch", "0.10.102"), ("push", "nightly"),
                           ("repository_dispatch", "nightly")):
            result, outputs, _, _ = self.resolve(event, DISPATCH_TAG=tag, WINDOWS_ONLY="true")
            self.assertNotEqual(result.returncode, 0)
            self.assertEqual(outputs, {})

    def test_nightly_never_shares_a_concurrency_group_with_a_release(self):
        group = self.workflow["concurrency"]["group"]
        self.assertFalse(self.workflow["concurrency"]["cancel-in-progress"])
        for event, tag, ref, expected in (
            ("push", None, "refs/tags/v0.10.102-rc1", "release-desktop-refs/tags/v0.10.102-rc1"),
            ("workflow_dispatch", "0.10.102", "refs/heads/main", "release-desktop-refs/heads/main"),
            ("repository_dispatch", None, "refs/heads/main", "release-desktop-refs/heads/main"),
            ("workflow_dispatch", "nightly", "refs/heads/main", "release-desktop-nightly"),
        ):
            with self.subTest(event=event, tag=tag):
                context = {"github.event_name": event, "inputs.tag": tag, "github.ref": ref,
                           "inputs.windows_only": False, "github.run_id": 100}
                self.assertEqual(github_expr(group, context), expected)
        for run_id in (100, 101):
            self.assertEqual(github_expr(group, {"inputs.windows_only": True, "github.run_id": run_id,
                                                "inputs.tag": "nightly", "github.ref": "refs/heads/main"}),
                             f"windows-qualification-{run_id}")
        report_if = self.jobs["nightly-report"]["if"]
        for event, tag, expected in (("workflow_dispatch", "nightly", True),
                                     ("workflow_dispatch", "0.10.102", False), ("push", None, False),
                                     ("repository_dispatch", None, False)):
            self.assertEqual(github_expr(report_if, {"github.event_name": event, "inputs.tag": tag, "inputs.windows_only": False,
                                                    "inputs.retain_nightly_artifacts": False,
                                                    "inputs.windows_runner_probe": False, "inputs.windows_cache_benchmark": False,
                                                    "github.ref": "refs/heads/main"}),
                             expected, (event, tag))
        self.assertEqual(self.jobs["nightly-report"]["permissions"], {"issues": "write"})

    def test_candidate_workflow_build_cannot_modify_the_shared_nightly_tracker(self):
        condition = self.jobs["nightly-report"]["if"]
        context = {"inputs.tag": "nightly", "inputs.windows_only": False,
                   "inputs.retain_nightly_artifacts": False,
                   "inputs.windows_runner_probe": False, "inputs.windows_cache_benchmark": False}
        self.assertTrue(github_expr(condition, dict(context, **{"github.ref": "refs/heads/main"})))
        for ref in ("refs/heads/compiler-candidate", "refs/tags/compiler-candidate"):
            with self.subTest(ref=ref):
                self.assertFalse(github_expr(condition, dict(context, **{"github.ref": ref})))

    def test_isolated_runner_probe_cannot_certify_the_shared_nightly_tracker(self):
        condition = self.jobs["nightly-report"]["if"]
        context = {"inputs.tag": "nightly", "inputs.windows_only": False,
                   "inputs.retain_nightly_artifacts": False,
                   "inputs.windows_runner_probe": False, "inputs.windows_cache_benchmark": False,
                   "github.ref": "refs/heads/main"}
        self.assertTrue(github_expr(condition, context))
        for flag in ("inputs.windows_runner_probe", "inputs.windows_cache_benchmark",
                     "inputs.windows_only", "inputs.retain_nightly_artifacts"):
            with self.subTest(flag=flag):
                self.assertFalse(github_expr(condition, dict(context, **{flag: True})))

    def test_incomplete_nightly_results_cannot_close_the_tracker(self):
        script = self.jobs["nightly-report"]["steps"][0]["run"]
        green = {f"RESULT_{key}": "success" for key in (
            "META", "MACOS_ARM64", "MACOS_X86_64", "WINDOWS", "LINUX")}
        base = dict(green, REPO="wey-gu/mem-releases", RUN_URL="https://example.invalid/run/1",
                    VERSION="0.10.102-nightly.20261014", SOURCE_REF=NIGHTLY_SHA,
                    FAKE_GH_ISSUES=json.dumps([{"number": 7, "title": "Nightly release-shape build is failing"}]))
        for changed, expected in (
            ({}, [["issue", "comment"], ["issue", "close"]]),
            ({"RESULT_WINDOWS": "skipped"}, [["issue", "comment"]]),
            ({"RESULT_META": ""}, [["issue", "comment"]]),
        ):
            with self.subTest(results=changed):
                result, _, calls, _ = self.run_script(script, dict(base, **changed))
                self.assertEqual(result.returncode, 0, result.stderr)
                writes = [call["args"][:2] for call in calls if call["args"][:2] != ["issue", "list"]]
                self.assertEqual(writes, expected)

    def test_nightly_report_tracks_one_issue(self):
        script = self.jobs["nightly-report"]["steps"][0]["run"]
        title = "Nightly release-shape build is failing"
        green = {f"RESULT_{k}": "success" for k in ("META", "MACOS_ARM64", "MACOS_X86_64",
                                                     "WINDOWS", "LINUX")}
        base = dict(green, REPO="wey-gu/mem-releases", RUN_URL="https://example.invalid/run/1",
                    VERSION="0.10.102-nightly.20261014", SOURCE_REF=NIGHTLY_SHA)
        open_issue = json.dumps([{"number": 7, "title": title}])
        other_issue = json.dumps([{"number": 8, "title": title + " (old)"}])
        for env, expected in (
            ({"RESULT_WINDOWS": "failure"}, [["issue", "create"]]),
            ({"RESULT_META": "failure", "FAKE_GH_ISSUES": other_issue}, [["issue", "create"]]),
            ({"RESULT_LINUX": "cancelled", "FAKE_GH_ISSUES": open_issue}, [["issue", "comment", "7"]]),
            ({"FAKE_GH_ISSUES": open_issue}, [["issue", "comment", "7"], ["issue", "close", "7"]]),
            ({}, []),
        ):
            with self.subTest(env=env):
                result, _, calls, summary = self.run_script(script, dict(base, **env))
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("Nightly release-shape result", summary)
                writes = [c["args"][:3] if c["args"][1] != "create" else c["args"][:2]
                          for c in calls if c["args"][:2] != ["issue", "list"]]
                self.assertEqual(writes, expected)
                for call in calls:
                    if call["args"][:2] == ["issue", "create"]:
                        self.assertEqual(call["args"][call["args"].index("--title") + 1], title)

    def test_opt_in_nightly_artifact_retention_is_isolated_from_rc_and_ga(self):
        result, outputs, _, summary = self.resolve(
            "workflow_dispatch", DISPATCH_TAG="nightly", DISPATCH_PUBLISH="false",
            RETAIN_NIGHTLY_ARTIFACTS="true", DISPATCH_SOURCE_REF=NIGHTLY_SHA,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(outputs["is_nightly"], "true")
        self.assertEqual(outputs["retain_nightly_artifacts"], "true")
        self.assertEqual(outputs["source_sha_short"], NIGHTLY_SHA[:12])
        self.assertEqual((outputs["is_dry_run"], outputs["run_publish"], outputs["run_vulkan"]),
                         ("false", "false", "false"))
        self.assertIn(f"nightly-desktop-*-{NIGHTLY_SHA[:12]}", summary)

        extra = {"github.event_name": "workflow_dispatch", "inputs.tag": "nightly",
                 "inputs.retain_nightly_artifacts": True}
        self.assertEqual(self.side_effect_reachable(outputs, extra), [])
        retain_ctx = meta_context(outputs, extra)
        ordinary_nightly_ctx = meta_context(dict(outputs, retain_nightly_artifacts="false"),
                                            dict(extra, **{"inputs.retain_nightly_artifacts": False}))
        rc_ctx = meta_context({"version": "0.10.102-rc1", "is_dry_run": "true",
                               "run_publish": "false", "run_vulkan": "false",
                               "is_nightly": "false", "retain_nightly_artifacts": "false",
                               "source_sha_short": ""},
                              {"github.event_name": "push", "inputs.tag": None,
                               "inputs.retain_nightly_artifacts": False})

        expected_opt_in = {
            "build-macos-arm64": ["nightly-desktop-macos-arm64-${{ needs.meta.outputs.source_sha_short }}"],
            "build-macos-x86_64": ["nightly-desktop-macos-x86_64-${{ needs.meta.outputs.source_sha_short }}"],
            "build-windows": ["nightly-desktop-windows-x86_64-${{ needs.meta.outputs.source_sha_short }}"],
            "build-linux-deb-appimage": [
                "nightly-desktop-linux-deb-appimage-${{ needs.meta.outputs.source_sha_short }}",
                "nightly-desktop-linux-rpm-${{ needs.meta.outputs.source_sha_short }}",
            ],
        }
        for job, expected_names in expected_opt_in.items():
            steps = self.jobs[job]["steps"]
            opt_in_uploads = [s for s in steps
                              if str(s.get("uses", "")).startswith("actions/upload-artifact")
                              and s["with"]["name"].startswith("nightly-desktop-")]
            self.assertEqual([s["with"]["name"] for s in opt_in_uploads], expected_names, job)
            for upload in opt_in_uploads:
                self.assertEqual(upload["with"]["retention-days"], 7)
                self.assertTrue(github_expr(upload["if"], retain_ctx), upload["with"]["name"])
                self.assertFalse(github_expr(upload["if"], ordinary_nightly_ctx), upload["with"]["name"])
                self.assertFalse(github_expr(upload["if"], rc_ctx), upload["with"]["name"])
            # Standard RC/GA upload buckets stay disabled in opt-in nightly mode.
            std_uploads = [s for s in steps
                           if str(s.get("uses", "")).startswith("actions/upload-artifact")
                           and s["with"]["name"] in CPU_ARTIFACTS]
            for upload in std_uploads:
                self.assertFalse(github_expr(upload["if"], retain_ctx), upload["with"]["name"])

        # Smoke must run before the opt-in upload on smoked platforms.
        for job in ("build-macos-arm64", "build-linux-deb-appimage"):
            steps = self.jobs[job]["steps"]
            smoke_idx = next(i for i, s in enumerate(steps) if s.get("name") == "Smoke the packaged backend in isolation")
            upload_idx = next(i for i, s in enumerate(steps)
                              if str(s.get("uses", "")).startswith("actions/upload-artifact")
                              and s["with"]["name"].startswith("nightly-desktop-"))
            self.assertLess(smoke_idx, upload_idx, job)

        # Invalid combinations fail closed in meta.
        for event, env in (
            ("workflow_dispatch", {"DISPATCH_TAG": "nightly", "DISPATCH_PUBLISH": "true", "RETAIN_NIGHTLY_ARTIFACTS": "true"}),
            ("workflow_dispatch", {"DISPATCH_TAG": "0.10.102", "DISPATCH_PUBLISH": "false", "RETAIN_NIGHTLY_ARTIFACTS": "true"}),
            ("workflow_dispatch", {"DISPATCH_TAG": "0.10.102-rc1", "DISPATCH_PUBLISH": "false", "RETAIN_NIGHTLY_ARTIFACTS": "true"}),
            ("workflow_dispatch", {"DISPATCH_TAG": "nightly", "DISPATCH_PUBLISH": "false", "RETAIN_NIGHTLY_ARTIFACTS": "true", "WINDOWS_RUNNER_PROBE": "true"}),
            ("workflow_dispatch", {"DISPATCH_TAG": "nightly", "DISPATCH_PUBLISH": "false", "RETAIN_NIGHTLY_ARTIFACTS": "true", "WINDOWS_CACHE_BENCHMARK": "true"}),
            ("push", {"PUSH_REF": "v0.10.102-rc1", "RETAIN_NIGHTLY_ARTIFACTS": "true"}),
            ("repository_dispatch", {"PAYLOAD_REF": "v0.10.102-rc1", "PAYLOAD_VERSION": "0.10.102-rc1", "RETAIN_NIGHTLY_ARTIFACTS": "true"}),
        ):
            with self.subTest(event=event, env=env):
                bad, bad_out, _, _ = self.resolve(event, **env)
                self.assertNotEqual(bad.returncode, 0)
                self.assertEqual(bad_out, {})

        # meta itself remains reachable when probe flags are combined with retain_nightly_artifacts so it fails closed.
        self.assertTrue(github_expr(self.jobs["meta"]["if"], {
            "inputs.retain_nightly_artifacts": True,
            "inputs.windows_runner_probe": True,
            "inputs.windows_cache_benchmark": False,
        }))

    def test_nightly_provenance_script_writes_valid_sha256_manifest_and_smoke_fails_closed(self):
        import hashlib
        sample = self.tmp / "Nowledge Mem_0.10.102-nightly.20261225_aarch64.dmg"
        sample.write_bytes(b"nightly-installer-bytes")
        out_file = self.tmp / "provenance.json"
        step = self.step("build-macos-arm64", name="Write nightly artifact provenance (macOS arm64)")
        res, _, _, _ = self.run_script(step["run"], {
            "PLATFORM": "macos-arm64",
            "ARTIFACT_FILE_1": str(sample),
            "ARTIFACT_FILE_2": "",
            "PROVENANCE_OUT": str(out_file),
            "VERSION": "0.10.102-nightly.20261225",
            "SOURCE_SHA": NIGHTLY_SHA,
            "TOOLS_REPO": "wey-gu/mem-releases",
            "TOOLS_SHA": "b" * 40,
            "RUN_ID": "987654",
            "RUN_ATTEMPT": "1",
        })
        self.assertEqual(res.returncode, 0, res.stderr)
        data = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(data["channel"], "nightly-engineering")
        self.assertIs(data["published"], False)
        self.assertEqual(data["source_sha"], NIGHTLY_SHA)
        self.assertEqual(data["artifacts"], [{
            "file": sample.name,
            "size": len(b"nightly-installer-bytes"),
            "sha256": hashlib.sha256(b"nightly-installer-bytes").hexdigest(),
        }])

        # Missing release-smoke-core.sh fails closed when retain_nightly_artifacts=true.
        smoke_step = self.step("build-macos-arm64", name="Smoke the packaged backend in isolation")
        empty_dir = self.tmp / "no-smoke-src"
        empty_dir.mkdir()
        fail_res = subprocess.run(
            ["bash", "-e", "-c", smoke_step["run"]], cwd=empty_dir, capture_output=True, text=True,
            env={**os.environ, "PACKAGE": str(sample), "VERSION": "0.10.102-nightly.20261225",
                 "RETAIN_NIGHTLY": "true"},
        )
        self.assertNotEqual(fail_res.returncode, 0)
        self.assertIn("retain_nightly_artifacts requires scripts/release-smoke-core.sh",
                      fail_res.stdout + fail_res.stderr)

    def test_release_jobs_do_not_save_target_or_pnpm_caches_that_tag_runs_never_restore(self):
        for name, job in self.jobs.items():
            for step in job.get("steps", []):
                with self.subTest(job=name, step=step.get("name") or step.get("uses")):
                    self.assertFalse(str(step.get("uses", "")).startswith("Swatinem/rust-cache"))
                    self.assertNotIn("cache", (step.get("with") or {}) if str(step.get("uses", "")).startswith(
                        "actions/setup-node") else {})



class ReleaseShapeTriggerContractTest(unittest.TestCase):
    """release-shape-nightly.yml decides when to dispatch the nightly."""

    def setUp(self):
        import yaml
        self.workflow = yaml.safe_load(workflow_text("release-shape-nightly.yml"))
        self.steps = {s.get("id") or s["name"]: s for s in self.workflow["jobs"]["decide"]["steps"]}
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(subprocess.run, ["rm", "-rf", str(self.tmp)])
        gh = self.tmp / "bin" / "gh"
        gh.parent.mkdir()
        gh.write_text(FAKE_GH)
        gh.chmod(0o755)
        self.log = self.tmp / "gh.log"

    def run_step(self, step, env, cwd=None):
        self.log.write_text("")
        output, summary = self.tmp / "output", self.tmp / "summary"
        output.write_text("")
        summary.write_text("")
        result = subprocess.run(
            ["bash", "-e", "-c", step["run"]], cwd=cwd or self.tmp, capture_output=True, text=True,
            check=False,
            env={"PATH": str(self.tmp / "bin") + os.pathsep + os.environ["PATH"],
                 "FAKE_GH_LOG": str(self.log), "GITHUB_OUTPUT": str(output),
                 "GITHUB_STEP_SUMMARY": str(summary), "GITHUB_REPOSITORY": "wey-gu/mem-releases",
                 "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": os.devnull, **env},
        )
        values = dict(line.split("=", 1) for line in output.read_text().splitlines() if "=" in line)
        calls = [json.loads(line) for line in self.log.read_text().splitlines()]
        return result, values, calls

    def test_polls_hourly_and_only_reads_the_source(self):
        self.assertEqual(self.workflow[True]["schedule"], [{"cron": "17 * * * *"}])
        self.assertEqual(self.workflow["permissions"], {"contents": "read", "actions": "write"})
        checkout = self.steps["Fetch nowledge-co/mem main (trees only)"]["with"]
        self.assertEqual((checkout["repository"], checkout["ref"], checkout["filter"],
                          checkout["persist-credentials"]), ("nowledge-co/mem", "main", "blob:none", False))
        self.assertIn("secrets.MEM_REPO_TOKEN", checkout["token"])

    def test_fingerprint_tracks_cargo_manifests_lockfiles_and_compiled_gitlinks(self):
        repo = self.tmp / "mem"
        repo.mkdir()

        def git(*args):
            return subprocess.run(["git", *args], cwd=repo, check=True, capture_output=True, text=True,
                                  env={**os.environ, "GIT_CONFIG_NOSYSTEM": "1",
                                       "GIT_CONFIG_GLOBAL": os.devnull})

        def write(path, text):
            (repo / path).parent.mkdir(parents=True, exist_ok=True)
            (repo / path).write_text(text)
            git("add", path)

        def commit(message):
            git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit",
                "--no-gpg-sign", "-qm", message)

        def gitlink(path, sha):
            git("update-index", "--add", "--cacheinfo", f"160000,{sha},{path}")

        git("init", "-q")
        for path in ("nmem-rs/Cargo.toml", "nmem-rs/Cargo.lock", "nmem-rs/bazel-Cargo.lock",
                     "integrations/hawdb/kuzu-Cargo.lock", "integrations/hawdb/nightly-server.Cargo.lock",
                     "nowledge-graph/package.json", "nmem-rs/src/lib.rs"):
            write(path, "v1\n")
        gitlink("hawdb", "1" * 40)
        gitlink("upstream_forks/ladybug", "2" * 40)
        gitlink("community", "3" * 40)
        commit("base")
        step = self.steps["fingerprint"]

        def fingerprint():
            result, values, _ = self.run_step(step, {})
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(values["sha"], git("rev-parse", "HEAD").stdout.strip())
            self.assertIn(values["after_daily_slot"], ("true", "false"))
            self.assertRegex(values["day"], r"^\d{8}$")
            return values["deps"]

        base = fingerprint()
        for change, expect_changed in (
            (lambda: write("nmem-rs/src/lib.rs", "v2\n"), False),
            (lambda: write("nowledge-graph/package.json", "v2\n"), False),
            (lambda: gitlink("community", "4" * 40), False),
            (lambda: write("nmem-rs/Cargo.lock", "v2\n"), True),
            (lambda: write("integrations/hawdb/kuzu-Cargo.lock", "v2\n"), True),
            (lambda: write("nmem-rs/Cargo.toml", "v2\n"), True),
            (lambda: write("nowledge-graph/src-tauri/Cargo.toml", "new\n"), True),
            (lambda: gitlink("upstream_forks/ladybug", "5" * 40), True),
            (lambda: gitlink("hawdb", "6" * 40), True),
            # Files that change every crate's compiler flags without a
            # manifest change (W14's strip=symbols went cold this way).
            (lambda: write("rust-toolchain.toml", "v1\n"), True),
            (lambda: write(".cargo/config.toml", "v1\n"), True),
            (lambda: write("nowledge-graph/src-tauri/.cargo/config.toml", "v1\n"), True),
            (lambda: write("integrations/hawdb/prepare-nightly-server.py", "v1\n"), True),
            (lambda: write("nowledge-graph/scripts/build-rust-bundle.sh", "v1\n"), True),
            (lambda: write("nowledge-graph/scripts/build-rust-bundle.ps1", "v1\n"), True),
            (lambda: write("tests/testdata/dependency-locks/prepare-nightly-server.py", "v1\n"), False),
            (lambda: write("nowledge-graph/scripts/build-rust-bundle.test.mjs", "v1\n"), False),
            (lambda: write("docs/cargo/config.toml.md", "v1\n"), False),
        ):
            change()
            commit("change")
            current = fingerprint()
            with self.subTest(fingerprint=current, expect_changed=expect_changed):
                self.assertEqual(current != base, expect_changed)
            base = current

    def test_decide_dispatches_on_new_dependencies_daily_or_force_but_never_beside_a_release(self):
        step = self.steps["decide"]
        idle = json.dumps([{"databaseId": 1, "status": "completed"}])
        busy = json.dumps([{"databaseId": 1, "status": "completed"}, {"databaseId": 2, "status": "queued"}])
        for force, deps_seen, day_seen, after, runs, expected in (
            ("", "true", "true", "true", idle, None),
            ("", "true", "", "false", idle, None),
            ("", "", "true", "false", idle, "dependencies"),
            ("", "", "", "true", idle, "dependencies"),
            ("", "true", "", "true", idle, "daily"),
            ("true", "true", "true", "false", idle, "manual"),
            ("", "", "", "true", busy, None),
            ("true", "true", "true", "true", busy, None),
        ):
            with self.subTest(force=force, deps_seen=deps_seen, day_seen=day_seen, after=after, runs=runs):
                result, values, calls = self.run_step(step, {
                    "FORCE": force, "DEPS_SEEN": deps_seen, "DAY_SEEN": day_seen,
                    "AFTER_DAILY_SLOT": after, "FAKE_GH_RUNS": runs, "GH_TOKEN": "t"})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(values["build"], "true" if expected else "false")
                self.assertEqual(values.get("reason"), expected)
        result, values, _ = self.run_step(step, {"DEPS_SEEN": "", "FAKE_GH_FAIL": "1", "GH_TOKEN": "t"})
        self.assertNotEqual(result.returncode, 0, "An unknown release state must not dispatch")
        self.assertNotIn("build", values)

    def test_markers_and_dispatch_follow_the_decision(self):
        steps = self.workflow["jobs"]["decide"]["steps"]
        names = [s.get("name") for s in steps]
        dispatch = self.steps["Dispatch the nightly release-shape build"]
        # Markers are saved only for a dispatched nightly, before the dispatch.
        for name in ("Mark this dependency fingerprint as built", "Mark today's daily nightly as dispatched",
                     "Prepare marker"):
            self.assertIn("steps.decide.outputs.build == 'true'", self.steps[name]["if"])
            self.assertLess(names.index(name), names.index(dispatch["name"]))
        self.assertEqual(dispatch["if"], "steps.decide.outputs.build == 'true'")
        result, _, calls = self.run_step(dispatch, {"SOURCE_SHA": NIGHTLY_SHA, "REASON": "daily",
                                                    "DEPS": "abc", "GH_TOKEN": "t"})
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual([c["args"] for c in calls], [[
            "workflow", "run", "release-desktop.yml", "-R", "wey-gu/mem-releases", "--ref", "main",
            "-f", "tag=nightly", "-f", f"source_ref={NIGHTLY_SHA}"]])


class HostedCargoResolutionContract(unittest.TestCase):
    def test_valid_cargo_outside_home_bin_passes_and_broken_cargo_fails(self):
        script = step_script(job_section(workflow_text("release-desktop.yml"), "build-macos-arm64"),
                             "Pin default toolchain + sanity check cargo")
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            home = root / "home"
            home.mkdir()
            binary = root / "homebrew-bin"
            binary.mkdir()
            cargo = binary / "cargo"
            cargo.write_text('#!/bin/sh\nprintf "cargo 1.99.1\\n"\nexit "${TEST_CARGO_EXIT:-0}"\n')
            cargo.chmod(0o755)
            rustup = binary / "rustup"
            rustup.write_text('#!/bin/sh\nif [ "$1" = which ]; then printf "%s\\n" "' + str(cargo) + '"; fi\n')
            rustup.chmod(0o755)
            # The preceding source setup action exports this for the workaround.
            env = dict(os.environ, HOME=str(home), PATH=str(binary) + ":/usr/bin:/bin",
                       RUSTUP_TOOLCHAIN="1.99.1")
            self.assertFalse((home / ".cargo/bin").exists())
            good = subprocess.run(["bash", "-c", script], env=env, capture_output=True, text=True)
            self.assertEqual(good.returncode, 0, good.stdout + good.stderr)
            broken = subprocess.run(["bash", "-c", script], env=dict(env, TEST_CARGO_EXIT="7"),
                                    capture_output=True, text=True)
            self.assertNotEqual(broken.returncode, 0)


if __name__ == "__main__":
    unittest.main()


class NightlyWindowsRunnerDefaultTest(unittest.TestCase):
    def test_nightly_windows_defaults_to_github_hosted(self):
        # windows-book ran out of disk and turned nightlies red for reasons
        # unrelated to the source; the self-hosted box is opt-in only.
        workflow = load_release_desktop()
        dispatch = workflow.get("on", workflow.get(True))["workflow_dispatch"]["inputs"]["windows_runner"]
        self.assertEqual(dispatch["default"], "hosted")
        mode = next(s for s in workflow["jobs"]["select-windows-runner"]["steps"] if s.get("id") == "mode")
        self.assertEqual(mode["env"]["MODE"], "${{ inputs.windows_runner || 'hosted' }}")


class RustupInstalledToolchainContract(unittest.TestCase):
    def assert_installed_channel(self, text):
        import yaml
        workflow = yaml.safe_load(text)
        selected = workflow.get("env", {}).get("RUSTUP_TOOLCHAIN")
        self.assertIsInstance(selected, str, "A source rust-toolchain.toml overrides rustup default")
        self.assertRegex(selected, r"^(?:\d+\.\d+\.\d+|nightly-\d{4}-\d{2}-\d{2})$")
        installed = []
        for job in workflow["jobs"].values():
            for step in job.get("steps", []):
                action = str(step.get("uses", ""))
                if action.startswith("dtolnay/rust-toolchain@"):
                    installed.append(step.get("with", {}).get("toolchain", action.split("@", 1)[1]))
                installed += re.findall(
                    r"(?:rustup (?:default|toolchain install)|--default-toolchain)\s+(\S+)",
                    step.get("run", ""),
                )
        self.assertTrue(installed, "The runtime pin must have an installer")
        self.assertEqual(set(installed), {selected})
        for job in workflow["jobs"].values():
            self.assertEqual(job.get("env", {}).get("RUSTUP_TOOLCHAIN", selected), selected)
            for step in job.get("steps", []):
                self.assertEqual(step.get("env", {}).get("RUSTUP_TOOLCHAIN", selected), selected)

    def test_dated_nightly_requires_an_exact_matching_installer(self):
        fixture = """env:
  RUSTUP_TOOLCHAIN: nightly-2026-11-25
jobs:
  build:
    steps:
      - uses: dtolnay/rust-toolchain@stable
        with:
          toolchain: nightly-2026-11-25
"""
        self.assert_installed_channel(fixture)
        for wrong in (
            fixture.replace("nightly-2026-11-25", "nightly"),
            fixture.replace("toolchain: nightly-2026-11-25", "toolchain: nightly-2026-11-24"),
            fixture.replace("        with:\n          toolchain: nightly-2026-11-25\n", ""),
            fixture.replace("      - uses: dtolnay/rust-toolchain@stable\n        with:\n          toolchain: nightly-2026-11-25\n", "      - run: rustc --version\n"),
        ):
            with self.subTest(workflow=wrong), self.assertRaises(AssertionError):
                self.assert_installed_channel(wrong)

    def test_real_rustup_runtime_pin_beats_a_checkout_override_without_installing(self):
        # Use the already-installed default twice under distinct identifiers.
        # This exercises rustup's actual precedence without toolchain downloads.
        env = dict(os.environ)
        env.pop("RUSTUP_TOOLCHAIN", None)
        with tempfile.TemporaryDirectory() as directory:
            def run(args, selected_env=env):
                result = subprocess.run(args, cwd=directory, env=selected_env,
                                        capture_output=True, text=True, timeout=30)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                return result.stdout.strip()
            default = run(["rustup", "default"]).split()[0]
            sysroot = run(["rustup", "run", default, "rustc", "--print", "sysroot"])
            Path(directory, "rust-toolchain.toml").write_text(
                "[toolchain]\npath = " + json.dumps(sysroot) + "\n")
            baseline = run(["rustup", "show", "active-toolchain"])
            restored = run(["rustup", "show", "active-toolchain"], dict(env, RUSTUP_TOOLCHAIN=default))
            self.assertIn("rust-toolchain.toml", baseline)
            self.assertIn("RUSTUP_TOOLCHAIN", restored)
            self.assertEqual(restored.split()[0], default)
            self.assertNotEqual(baseline.split()[0], restored.split()[0])


class SccacheVersionPinTest(unittest.TestCase):
    def test_every_sccache_action_pins_the_same_version(self):
        # An unpinned sccache-action installs the newest sccache; a new
        # version changes cache keys and made 0.10.123-rc3 build everything
        # cold (about 10% hits on every platform).
        versions = set()
        for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
            text = path.read_text()
            for match in re.finditer(r"uses: mozilla-actions/sccache-action@\S+\n((?: +.*\n){0,6})", text):
                found = re.search(r'version: "(v\d+\.\d+\.\d+)"', match.group(1))
                self.assertIsNotNone(found, f"{path.name}: sccache-action without a pinned version")
                versions.add(found.group(1))
        self.assertEqual(len(versions), 1, versions)


class SourcePinnedRustSelectionTest(unittest.TestCase):
    script = ROOT / ".github/actions/setup-source-rust/source-toolchain.sh"

    def fixture(self, root, channel, helper_exit=None):
        root.joinpath("rust-toolchain.toml").write_text(
            '[toolchain]\nchannel = ' + json.dumps(channel) + '\n')
        if helper_exit is not None:
            root.joinpath("rust-toolchain-version.txt").write_text("source identity\n")
            helper = root / "bazel/release/install-rust-toolchain.sh"
            helper.parent.mkdir(parents=True, exist_ok=True)
            helper.write_text(
                '#!/bin/bash\nset -eu\ntest "$(cd "$1" && pwd -P)" = "$(pwd -P)"\n'
                'printf "%s" "$RUSTUP_TOOLCHAIN" > verified-channel.txt\n'
                'exit ' + str(helper_exit) + '\n')

    def run_script(self, root, operation):
        env = dict(os.environ, RUSTUP_TOOLCHAIN="nightly-2026-11-25",
                   GITHUB_ENV=str(root / "env"), GITHUB_OUTPUT=str(root / "output"))
        env["PATH"] = str(root / "bin") + os.pathsep + env["PATH"]
        return subprocess.run(["bash", str(self.script), operation, str(root)],
                              cwd=root, env=env, capture_output=True, text=True, timeout=10)

    def test_source_channel_overrides_workflow_bootstrap_and_preserves_legacy_refs(self):
        for channel in ("1.99.1", "1.98.1", "nightly-2026-11-25", None):
            with self.subTest(channel=channel), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                if channel:
                    self.fixture(root, channel, 0 if channel.startswith("nightly-") else None)
                result = self.run_script(root, "select")
                self.assertEqual(result.returncode, 0, result.stderr)
                selected = channel or "1.99.1"
                self.assertEqual(root.joinpath("env").read_text(),
                                 "RUSTUP_TOOLCHAIN=" + selected + "\n")
                self.assertEqual(root.joinpath("output").read_text(),
                                 "channel=" + selected + "\n")
                if channel and channel.startswith("nightly-"):
                    verified = self.run_script(root, "verify")
                    self.assertEqual(verified.returncode, 0, verified.stderr)
                    self.assertEqual(root.joinpath("verified-channel.txt").read_text(), channel)

    def test_partial_or_invalid_source_pins_refuse_before_installation(self):
        for state in ("identity-only", "helper-only", "nightly-without-identity", "rolling", "duplicate", "other-section"):
            with self.subTest(state=state), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.fixture(root, "nightly-2026-11-25", 0)
                if state == "identity-only":
                    root.joinpath("bazel/release/install-rust-toolchain.sh").unlink()
                elif state == "helper-only":
                    root.joinpath("rust-toolchain-version.txt").unlink()
                elif state == "nightly-without-identity":
                    root.joinpath("bazel/release/install-rust-toolchain.sh").unlink()
                    root.joinpath("rust-toolchain-version.txt").unlink()
                elif state == "rolling":
                    root.joinpath("rust-toolchain.toml").write_text('[toolchain]\nchannel = "nightly"\n')
                elif state == "duplicate":
                    with root.joinpath("rust-toolchain.toml").open("a") as file:
                        file.write('channel = "1.99.1"\n')
                else:
                    root.joinpath("rust-toolchain.toml").write_text('[other]\nchannel = "1.99.1"\n')
                result = self.run_script(root, "select")
                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertFalse(root.joinpath("env").exists(), "invalid source was admitted")
                self.assertFalse(root.joinpath("verified-channel.txt").exists())

    def test_source_verification_failure_and_wrong_legacy_compiler_are_terminal(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.fixture(root, "nightly-2026-11-25", 7)
            result = self.run_script(root, "verify")
            self.assertEqual(result.returncode, 7, result.stdout + result.stderr)
            self.assertEqual(root.joinpath("verified-channel.txt").read_text(), "nightly-2026-11-25")
        for installed, expected_exit in (("1.99.1", 0), ("1.102.0-nightly", 1)):
            with self.subTest(installed=installed), tempfile.TemporaryDirectory() as directory:
                root = Path(directory)
                self.fixture(root, "1.99.1")
                compiler = root / "bin/rustc"
                compiler.parent.mkdir()
                compiler.write_text('#!/bin/sh\nprintf "release: ' + installed + '\\n"\n')
                compiler.chmod(0o700)
                result = self.run_script(root, "verify")
                self.assertEqual(result.returncode, expected_exit, result.stdout + result.stderr)

    def test_source_checkout_builders_use_verified_source_channel_before_consumers(self):
        import yaml
        workflows = ["build-rust-bundle.yml", "release-desktop.yml", "release-mobile.yml",
                     "macos-self-hosted-bench.yml", "rpm-test.yml", "test-windows-bazel.yml"]
        refs = set()
        consumers = 0
        for name in workflows:
            workflow = yaml.safe_load(workflow_text(name))
            self.assertNotIn("RUSTUP_TOOLCHAIN", workflow.get("env", {}), name)
            for job_name, job in workflow["jobs"].items():
                steps = job.get("steps", [])
                checkouts = [i for i, step in enumerate(steps)
                             if step.get("with", {}).get("repository") == "nowledge-co/mem"]
                if not checkouts:
                    continue
                consumers += 1
                setups = [(i, step) for i, step in enumerate(steps)
                          if str(step.get("uses", "")).startswith("wey-gu/mem-releases/.github/actions/setup-source-rust@")]
                self.assertEqual(len(setups), 1, (name, job_name))
                index, setup = setups[0]
                self.assertLess(checkouts[0], index, (name, job_name))
                self.assertNotIn("if", setup, "Every runner must select the source compiler")
                self.assertRegex(setup["uses"], r"@[0-9a-f]{40}$")
                refs.add(setup["uses"])
                for step in steps[index + 1:]:
                    self.assertNotIn("toolchain: nightly-", str(step))
                    self.assertNotIn("rustup default nightly-", step.get("run", ""))
                for i, step in enumerate(steps):
                    if "rust-cache@" in str(step.get("uses", "")) or "rustup default " in step.get("run", ""):
                        self.assertLess(index, i, (name, job_name))
        self.assertEqual(consumers, 12)
        self.assertEqual(len(refs), 1, "All source workflows must share the reviewed installer")
        action = yaml.safe_load((ROOT / ".github/actions/setup-source-rust/action.yml").read_text())
        steps = action["runs"]["steps"]
        self.assertIn("source-toolchain.sh\" select", steps[0]["run"])
        self.assertEqual(steps[1]["with"]["toolchain"], "${{ steps.source.outputs.channel }}")
        self.assertIn("source-toolchain.sh\" verify", steps[2]["run"])


class PdfiumCacheAuthorityTest(unittest.TestCase):
    def test_cache_scan_cannot_override_the_compiled_pdfium_receipt(self):
        workflow = load_release_desktop()
        repair = next(step for step in workflow["jobs"]["build-windows"]["steps"]
                      if step.get("name") == "Resolve or repair the PDFium runtime cache")
        self.assertIn("cargo clean -p liteparse-pdfium-sys", repair["run"])
        self.assertNotIn("PDFIUM_LIB_PATH=", repair["run"],
                         "A cache scan cannot certify the library used by this source build")


class YieldNightlyContractTest(unittest.TestCase):
    """A release cancels a nightly holding the Mac mini; the job always runs so nothing skips."""

    def test_release_yields_the_mac_mini(self):
        import yaml
        wf = yaml.safe_load((ROOT / ".github/workflows/release-desktop.yml").read_text())
        job = wf["jobs"]["yield-nightly"]
        self.assertNotIn("if", job)
        step = job["steps"][0]
        self.assertIn("inputs.tag != 'nightly'", step["if"])
        self.assertTrue(step["continue-on-error"])
        self.assertIn("release-desktop nightly", step["run"])
        self.assertIn("release-desktop nightly", wf["run-name"])


class SelfHostedMacWorkspaceWriteTest(unittest.TestCase):
    def test_macos_jobs_restore_workspace_write_before_checkout(self):
        # nowledge-co/mem#14981: a read-only directory left by a previous job
        # made checkout's clean fail with EACCES on the reused Mac mini.
        jobs = load_release_desktop()["jobs"]
        for job in ("build-macos-arm64", "build-macos-x86_64"):
            with self.subTest(job=job):
                first = jobs[job]["steps"][0]
                self.assertEqual(first["name"], "Restore owner write on the self-hosted workspace")
                self.assertEqual(first["if"], "runner.environment == 'self-hosted'")
                self.assertIn('chmod -R u+w "$GITHUB_WORKSPACE"', first["run"])
                self.assertIn("-name 'nmem-release-smoke.*' -mmin +60", first["run"])
                self.assertTrue(str(jobs[job]["steps"][1].get("uses", "")).startswith("actions/checkout"))

    def test_macos_bench_restores_workspace_write_before_checkout(self):
        import yaml
        bench = yaml.safe_load(workflow_text("macos-self-hosted-bench.yml"))
        steps = bench["jobs"]["build"]["steps"]
        self.assertEqual(steps[0]["name"], "Restore owner write on the self-hosted workspace")
        self.assertEqual(steps[0]["if"], "runner.environment == 'self-hosted'")
        self.assertIn('chmod -R u+w "$GITHUB_WORKSPACE"', steps[0]["run"])
        self.assertTrue(str(steps[1].get("uses", "")).startswith("actions/checkout"))


class BazelRemoteCacheDisabledTest(unittest.TestCase):
    def test_no_workflow_enables_bazel_gcs_remote_cache(self):
        import yaml
        for path in sorted((ROOT / ".github/workflows").glob("*.yml")):
            with self.subTest(workflow=path.name):
                wf = yaml.safe_load(path.read_text(encoding="utf-8"))
                wf_env = wf.get("env") or {}
                self.assertFalse(wf_env.get("NMEM_BAZEL_REMOTE_CACHE"))
                for key in wf_env:
                    self.assertFalse(key.startswith("GCP_BAZEL_CACHE_"), f"{path.name} sets {key}")
                for job_name, job in (wf.get("jobs") or {}).items():
                    job_env = job.get("env") or {}
                    self.assertFalse(job_env.get("NMEM_BAZEL_REMOTE_CACHE"), f"{path.name}:{job_name}")
                    for key in job_env:
                        self.assertFalse(key.startswith("GCP_BAZEL_CACHE_"), f"{path.name}:{job_name} sets {key}")
                    for step in job.get("steps") or []:
                        self.assertNotEqual(step.get("name"), "Authenticate Bazel remote cache")
                        self.assertFalse(str(step.get("uses", "")).startswith("google-github-actions/auth"))

    def test_bazel_workflows_drop_unused_id_token_permission(self):
        import yaml
        for name in ("release-desktop.yml", "macos-self-hosted-bench.yml", "test-windows-bazel.yml"):
            with self.subTest(workflow=name):
                wf = yaml.safe_load(workflow_text(name))
                self.assertNotIn("id-token", wf.get("permissions") or {})
