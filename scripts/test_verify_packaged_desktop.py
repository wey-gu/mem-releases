"""Fail-closed parser, execution and aggregate guards; not native package proof."""

import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch
import unittest
from types import SimpleNamespace

from desktop_version_receipts import accept, validate_build_identity
from verify_packaged_desktop import PLATFORM_ARTIFACTS, PLATFORMS, command, exact_version, installed_cli, runtime_is_ready, unique
from verify_packaged_desktop import validate_server_output, verify
from verify_packaged_desktop import cli_command
from verify_packaged_desktop import validate_windows_package_record, windows_package_registration


@unittest.skipIf(os.name == "nt", "POSIX installed CLI directory identity")
class InstalledCliDirectoryContract(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="installed cli ")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        self.wrapper = self.home / ".local/bin/nmem"
        self.wrapper.parent.mkdir(parents=True)
        self.wrapper.write_text("#!/bin/sh\nprintf 'nmem 0.10.104\\n'\n")
        self.wrapper.chmod(0o755)
        self.env = {"HOME": str(self.home), "PATH": "/old-terminal-path"}

    def discover(self, directory):
        with patch("verify_packaged_desktop.terminal_path", return_value=str(directory)):
            return installed_cli(self.env)

    def test_directory_alias_preserves_terminal_selection_and_execution(self):
        alias = self.root / "terminal bin"
        alias.symlink_to(self.wrapper.parent, target_is_directory=True)
        selected = self.discover(alias)
        self.assertEqual(selected, alias / "nmem")
        self.assertEqual(self.env["PATH"], str(alias))
        self.assertEqual(command(cli_command(selected), env=self.env), "nmem 0.10.104")

    def test_foreign_directory_with_matching_executable_is_rejected(self):
        foreign = self.root / "foreign bin/nmem"
        foreign.parent.mkdir()
        foreign.write_bytes(self.wrapper.read_bytes())
        foreign.chmod(0o755)
        with self.assertRaisesRegex(RuntimeError, "Foreign CLI selected"):
            self.discover(foreign.parent)

    def test_foreign_leaf_link_to_installed_wrapper_is_rejected(self):
        foreign = self.root / "foreign bin/nmem"
        foreign.parent.mkdir()
        foreign.symlink_to(self.wrapper)
        with self.assertRaisesRegex(RuntimeError, "Foreign CLI selected"):
            self.discover(foreign.parent)

    def test_direct_resource_payload_is_rejected(self):
        resource = self.root / "resources/nmem"
        resource.parent.mkdir()
        self.wrapper.rename(resource)
        with self.assertRaisesRegex(RuntimeError, "Foreign CLI selected"):
            self.discover(resource.parent)

    def test_installed_leaf_link_to_resource_payload_remains_executable(self):
        resource = self.root / "resources/nmem"
        resource.parent.mkdir()
        self.wrapper.rename(resource)
        self.wrapper.symlink_to(resource)
        selected = self.discover(self.wrapper.parent)
        self.assertEqual(selected, self.wrapper)
        self.assertEqual(command(cli_command(selected), env=self.env), "nmem 0.10.104")


class PackagedVersionContract(unittest.TestCase):
    def test_windows_installer_and_executable_must_share_identity(self):
        app = r'C:\Users\fixture\Nowledge Mem\nowledge-mem.exe'
        good = {'DisplayName':'Nowledge Mem', 'DisplayVersion':'0.10.104',
                'InstallLocation':r'"C:\Users\fixture\Nowledge Mem"', 'MainBinaryName':'nowledge-mem.exe'}
        validate_windows_package_record(good, app, '0.10.104')
        for field, bad in (('DisplayVersion','0.10.103'), ('DisplayVersion','0.0.0'),
                           ('InstallLocation',r'C:\other\Nowledge Mem'), ('MainBinaryName','other.exe')):
            with self.subTest(field=field), self.assertRaises(RuntimeError):
                validate_windows_package_record(dict(good, **{field:bad}), app, '0.10.104')

    def test_server_marker_must_be_unique_and_correct(self):
        sha = 'a' * 40
        good = f'nmem-server 0.10.104 (aaaaaaaaaaaa, built 1)\nnmem-build-sha:{sha}'
        validate_server_output(good, '0.10.104', sha)
        for bad in ('', 'nmem-server 0.10.103', good + '\nnmem-build-sha:' + 'b' * 40,
                    good + f'\nnmem-build-sha:{sha}'):
            with self.subTest(output=bad), self.assertRaises(RuntimeError):
                validate_server_output(bad, '0.10.104', sha)

    def test_public_liveness_does_not_replace_detailed_readiness(self):
        healthy = {"status": "ok", "database_connected": True, "services_ready": True}
        self.assertTrue(runtime_is_ready(healthy))
        for field, bad in (("status", "error"), ("database_connected", False),
                           ("services_ready", False), ("services_ready", "true")):
            with self.subTest(field=field, bad=bad):
                self.assertFalse(runtime_is_ready(dict(healthy, **{field: bad})))
        self.assertFalse(runtime_is_ready({"status": "ok"}))

    def test_same_source_other_rc_run_is_rejected(self):
        run = {"path": ".github/workflows/release-desktop.yml", "status": "completed", "conclusion": "success",
               "event": "push", "head_branch": "v0.10.104-rc2", "head_sha": "c" * 40, "run_attempt": 1}
        validate_build_identity(run, "v0.10.104-rc2")
        with self.assertRaises(RuntimeError):
            validate_build_identity(dict(run, head_branch="v0.10.104-rc1"), "v0.10.104-rc2")
        with self.assertRaises(RuntimeError):
            validate_build_identity(dict(run, event="workflow_dispatch"), "v0.10.104-rc2")

    def test_direct_ga_dispatch_requires_exact_immutable_tools_tag(self):
        run = {"path": ".github/workflows/release-desktop.yml", "status": "completed", "conclusion": "success",
               "event": "workflow_dispatch", "head_branch": "v0.10.108", "head_sha": "c" * 40, "run_attempt": 1}
        validate_build_identity(run, "v0.10.108", "c" * 40)
        with self.assertRaises(RuntimeError):
            validate_build_identity(run, "v0.10.108")
        with self.assertRaises(RuntimeError):
            validate_build_identity(run, "v0.10.108", "d" * 40)
        for key, value in (("head_branch", "main"), ("head_branch", "v0.10.107"),
                           ("event", "repository_dispatch"), ("conclusion", "failure"),
                           ("path", "other.yml")):
            with self.subTest(key=key, value=value), self.assertRaises(RuntimeError):
                validate_build_identity(dict(run, **{key: value}), "v0.10.108", "c" * 40)

    def test_hosted_rc_dispatch_requires_success_and_exact_immutable_tag(self):
        tag = "v0.10.112-rc4"
        tools = "c" * 40
        run = {"path": ".github/workflows/release-desktop.yml", "status": "completed", "conclusion": "success",
               "event": "workflow_dispatch", "head_branch": tag, "head_sha": tools, "run_attempt": 1}
        validate_build_identity(run, tag, tools)
        for supplied_tag, supplied_tools, changes in (
            (tag, None, {}), (tag, "d" * 40, {}),
            (tag, tools, {"head_branch": "main"}),
            (tag, tools, {"head_branch": "v0.10.112-rc3"}),
            ("v0.10.112-rc0", tools, {"head_branch": "v0.10.112-rc0"}),
            ("v0.10.112-beta1", tools, {"head_branch": "v0.10.112-beta1"}),
            (tag, tools, {"event": "repository_dispatch"}),
            (tag, tools, {"path": "other.yml"}),
            (tag, tools, {"status": "in_progress"}),
            (tag, tools, {"conclusion": "cancelled"}),
            (tag, tools, {"conclusion": "failure"}),
        ):
            with self.subTest(tag=supplied_tag, changes=changes), self.assertRaises(RuntimeError):
                validate_build_identity(dict(run, **changes), supplied_tag, supplied_tools)

    def test_rc_tools_repair_retains_source_tag_and_pins_an_independent_tag(self):
        tag = "v0.10.112-rc4"
        tools_tag = "release-tools/0.10.112-rc4-r1"
        tools = "c" * 40
        run = {"path": ".github/workflows/release-desktop.yml", "status": "completed", "conclusion": "success",
               "event": "workflow_dispatch", "head_branch": tools_tag, "head_sha": tools, "run_attempt": 1}
        validate_build_identity(run, tag, tools, tools_tag=tools_tag)
        for source_tag, repair_tag, tools_sha, changes in (
            (tag, tools_tag, None, {}), (tag, tools_tag, "d" * 40, {}),
            (tag, "main", tools, {}), (tag, "release-tools/0.10.112-rc4-r0", tools, {}),
            (tag, "release-tools/0.10.112-rc3-r1", tools, {}),
            ("v0.10.112", tools_tag, tools, {}),
            (tag, tools_tag, tools, {"head_branch": "main"}),
            (tag, tools_tag, tools, {"head_branch": tag}),
            (tag, tools_tag, tools, {"event": "push"}),
            (tag, tools_tag, tools, {"conclusion": "failure"}),
        ):
            with self.subTest(tag=repair_tag, changes=changes), self.assertRaises(RuntimeError):
                validate_build_identity(dict(run, **changes), source_tag, tools_sha, tools_tag=repair_tag)

    def published_build(self):
        run = {"id": 123, "path": ".github/workflows/release-desktop.yml", "status": "completed",
               "conclusion": "failure", "event": "workflow_dispatch", "head_branch": "v0.10.108",
               "head_sha": "c" * 40, "run_attempt": 2}
        names = ("meta", "select-macos-runner", "select-windows-runner", "build-macos-arm64",
                 "build-macos-x86_64", "build-windows", "build-linux-deb-appimage", "publish")
        jobs = [{"name": name, "run_id": 123, "run_attempt": 2, "status": "completed",
                 "conclusion": "success"} for name in names]
        jobs[-1]["conclusion"] = "failure"
        jobs[-1]["steps"] = [
            {"name": name, "conclusion": "success"} for name in (
                "Upload to Cloudflare R2", "Update APT repo", "Publish APT landing",
                "Verify download delivery (R2 + optional APT + Worker)")]
        jobs[-1]["steps"].append({"name": "Create GitHub release (draft, on this public repo)",
                                 "conclusion": "failure"})
        return run, jobs

    def test_executed_builds_can_be_qualified_after_only_draft_upload_failed(self):
        run, jobs = self.published_build()
        validate_build_identity(run, "v0.10.108", "c" * 40, jobs=jobs)

    def test_draft_upload_failure_does_not_admit_unproven_builds(self):
        run, jobs = self.published_build()
        cases = []
        for index in range(len(jobs) - 1):
            for conclusion in ("failure", "skipped", "cancelled", None):
                changed = copy.deepcopy(jobs)
                changed[index]["conclusion"] = conclusion
                cases.append((f"{changed[index]['name']}:{conclusion}", run, changed))
        for field, value in (("run_id", 456), ("run_attempt", 1), ("status", "in_progress")):
            changed = copy.deepcopy(jobs)
            changed[0][field] = value
            cases.append((field, run, changed))
        cases.extend((
            ("missing build", run, jobs[1:]),
            ("duplicate build", run, jobs + jobs[:1]),
            ("missing jobs", run, None),
            ("cancelled producer", dict(run, conclusion="cancelled"), jobs),
            ("incomplete producer", dict(run, status="in_progress"), jobs),
            ("wrong tools", dict(run, head_sha="d" * 40), jobs),
            ("moving main", dict(run, head_branch="main"), jobs),
            ("another event", dict(run, event="push"), jobs),
        ))
        for index in range(len(jobs[-1]["steps"])):
            changed = copy.deepcopy(jobs)
            changed[-1]["steps"].pop(index)
            cases.append((f"missing publisher step {index}", run, changed))
        for name in ("signing failed", "Upload to Cloudflare R2"):
            changed = copy.deepcopy(jobs)
            changed[-1]["steps"].append({"name": name, "conclusion": "failure"})
            cases.append((name, run, changed))
        for name, candidate, inventory in cases:
            with self.subTest(name=name), self.assertRaises(RuntimeError):
                validate_build_identity(candidate, "v0.10.108", "c" * 40, jobs=inventory)
        with self.assertRaises(RuntimeError):
            validate_build_identity(dict(run, event="push", head_branch="v0.10.108-rc1"),
                                    "v0.10.108-rc1", "c" * 40, jobs=jobs)

    def test_existing_wrapper_without_terminal_path_registration_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            wrapper = Path(directory) / ".local/bin/nmem"
            wrapper.parent.mkdir(parents=True)
            wrapper.write_text("#!/bin/sh\nexit 0\n")
            wrapper.chmod(0o755)
            env = {"HOME": directory, "PATH": str(wrapper.parent)}
            with patch("verify_packaged_desktop.terminal_path", return_value="/usr/bin"):
                self.assertIsNone(installed_cli(env))
            with patch("verify_packaged_desktop.terminal_path", return_value=str(wrapper.parent)):
                self.assertEqual(installed_cli(env), wrapper)

    def test_concrete_matching_version_required(self):
        self.assertEqual(exact_version("nmem 0.10.104", "nmem", "0.10.104"), "0.10.104")
        for output in ("", "nmem 0", "nmem 0.0.0", "nmem @VERSION@", "nmem 0.10.103",
                       "0.10.104", "nmem 0.10.104\nold output", "nmem 0.10.104-extra"):
            with self.subTest(output=output), self.assertRaises(RuntimeError):
                exact_version(output, "nmem", "0.10.104")

    def test_real_subprocess_errors_are_not_success(self):
        with self.assertRaises(subprocess.CalledProcessError):
            command([sys.executable, "-c", "raise SystemExit(17)"])
        with self.assertRaises(subprocess.TimeoutExpired):
            command([sys.executable, "-c", "import time; time.sleep(10)"], timeout=0.05)
        self.assertEqual(command([sys.executable, "-c", "print('nmem 0.10.104')"]), "nmem 0.10.104")

    def test_ambiguous_payload_is_not_accepted(self):
        for candidates in ([], [Path("a"), Path("b")]):
            with self.subTest(candidates=candidates), self.assertRaises(RuntimeError):
                unique(candidates, "payload")

    @patch.dict(os.environ, {"VERIFY_RC_VERSION": "0.10.104-rc2"})
    def test_receipts_require_same_candidate_and_six_distinct_paths(self):
        sha = "a" * 40
        identity = {"release_tag": "v0.10.104-rc2", "build_workflow_sha": "c" * 40, "build_attempt": "1",
                    "artifacts": {name: str(i + 1) for i, name in enumerate(set(PLATFORM_ARTIFACTS.values()))}}
        template = {
            "schema": 1, "passed": True, "version": "0.10.104", "source_sha": sha,
            "build_run_id": "123", "package_sha256": "b" * 64,
            "health_details": {"version": "0.10.104", "build_sha": sha, "status": "ok",
                               "database_connected": True, "services_ready": True},
            "cli_output": "nmem 0.10.104",
            "server_output": f"nmem-server 0.10.104 (aaaaaaaaaaaa, built 123)\nnmem-build-sha:{sha}\nnmem-storage-build:public",
            "release_tag": identity["release_tag"], "build_workflow_sha": identity["build_workflow_sha"],
            "build_attempt": identity["build_attempt"],
        }
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            originals = {}
            for platform in PLATFORMS:
                receipt = dict(template, platform=platform, app_output=f"Nowledge Mem 0.10.104 ({platform})",
                               build_release_output=f"Nowledge Mem 0.10.104-rc2 ({platform})",
                               package=f"/tmp/Nowledge Mem_{platform}.bundle",
                               artifact_id=identity["artifacts"][PLATFORM_ARTIFACTS[platform]])
                if platform == 'win':
                    receipt['package'] = r'C:\fixture\Nowledge Mem_win.bundle'
                    receipt['app_command'] = [r'C:\fixture\Nowledge Mem\nowledge-mem.exe']
                    receipt['windows_package_registration'] = {
                        'DisplayName':'Nowledge Mem', 'DisplayVersion':'0.10.104',
                        'InstallLocation':r'"C:\fixture\Nowledge Mem"', 'MainBinaryName':'nowledge-mem.exe'}
                path = root / f"{platform}.json"
                originals[path] = receipt
                path.write_text(json.dumps(receipt))
            expected_assets = {f"Nowledge.Mem_{platform}.bundle": "sha256:" + "b" * 64 for platform in PLATFORMS}
            self.assertEqual(accept(root, "0.10.104", sha, "123", identity), expected_assets)
            windows = root / 'win.json'
            mutant = copy.deepcopy(originals[windows])
            mutant['windows_package_registration']['DisplayVersion'] = '0.10.103'
            windows.write_text(json.dumps(mutant))
            with self.assertRaisesRegex(RuntimeError, 'version'):
                accept(root, "0.10.104", sha, "123", identity)
            windows.write_text(json.dumps(originals[windows]))
            first = next(iter(originals))
            for field, bad in (("passed", False), ("version", "0.0.0"), ("source_sha", "c" * 40),
                               ("build_run_id", "122"), ("package_sha256", ""), ("package", ""),
                               ("package", "/tmp/Nowledge Mem_win.bundle"),
                               ("release_tag", "v0.10.104-rc1"), ("artifact_id", "999"),
                               ("build_workflow_sha", "d" * 40), ("build_attempt", "2"),
                               ("server_output", ""), ("server_output", "nmem-server 0.10.103"),
                               ("platform", "win"), ("app_output", "Nowledge Mem 0 (mac)"),
                               ("build_release_output", None),
                               ("build_release_output", f"Nowledge Mem 0.10.104 ({originals[first]['platform']})"),
                               ("build_release_output", f"Nowledge Mem 0.10.104-rc1 ({originals[first]['platform']})"),
                               ("cli_output", "nmem 0.10.103"),
                               ("health_details", {"version": "0.10.104", "build_sha": "unknown"})):
                mutant = copy.deepcopy(originals[first])
                mutant[field] = bad
                first.write_text(json.dumps(mutant))
                with self.subTest(field=field), self.assertRaises(RuntimeError):
                    accept(root, "0.10.104", sha, "123", identity)
            mutant = copy.deepcopy(originals[first])
            mutant['health_details'].update(status='error', database_connected=False, services_ready=False)
            first.write_text(json.dumps(mutant))
            with self.assertRaises(RuntimeError):
                accept(root, "0.10.104", sha, "123", identity)
            first.unlink()
            with self.assertRaises(RuntimeError):
                accept(root, "0.10.104", sha, "123", identity)


@unittest.skipUnless(os.name == 'nt', 'Requires real Windows cmd.exe')
class WindowsCommandContract(unittest.TestCase):
    def test_real_registry_readback_requires_installed_version(self):
        import uuid
        import winreg

        key = 'Software\\NowledgeMemReleaseAcceptance-' + str(uuid.uuid4())
        app = r'C:\fixture\Nowledge Mem\nowledge-mem.exe'
        handle = winreg.CreateKeyEx(winreg.HKEY_CURRENT_USER, key, 0, winreg.KEY_ALL_ACCESS | winreg.KEY_WOW64_64KEY)
        try:
            with handle:
                for name, value in {'DisplayName':'Nowledge Mem', 'DisplayVersion':'0.10.104',
                                    'InstallLocation':r'"C:\fixture\Nowledge Mem"',
                                    'MainBinaryName':'nowledge-mem.exe'}.items():
                    winreg.SetValueEx(handle, name, 0, winreg.REG_SZ, value)
                self.assertEqual(windows_package_registration(app, '0.10.104', key)['DisplayVersion'], '0.10.104')
                winreg.SetValueEx(handle, 'DisplayVersion', 0, winreg.REG_SZ, '0.10.103')
                with self.assertRaises(RuntimeError):
                    windows_package_registration(app, '0.10.104', key)
        finally:
            winreg.DeleteKeyEx(winreg.HKEY_CURRENT_USER, key, winreg.KEY_WOW64_64KEY)

    def test_spaced_wrapper_path_stdout_and_nonzero_exit(self):
        with tempfile.TemporaryDirectory(prefix='nmem CLI path ') as directory:
            wrapper = Path(directory) / 'nmem.cmd'
            wrapper.write_text('@echo off\necho nmem 0.10.104\nexit /b 0\n')
            self.assertEqual(command(cli_command(wrapper)), 'nmem 0.10.104')
            wrapper.write_text('@echo off\nexit /b 17\n')
            with self.assertRaises(subprocess.CalledProcessError):
                command(cli_command(wrapper))


class ProducerFailureContract(unittest.TestCase):
    def setUp(self):
        self.scratch = tempfile.TemporaryDirectory()
        self.addCleanup(self.scratch.cleanup)
        root = Path(self.scratch.name)
        package = root / 'candidate.dmg'
        package.write_bytes(b'package identity fixture')
        self.sha = 'a' * 40
        self.args = SimpleNamespace(
            package=package, app=None, platform='mac', version='0.10.104', source_sha=self.sha,
            release_tag='v0.10.104-rc2', build_run_id='123', build_workflow_sha='c' * 40,
            build_attempt='1', artifact_id='1', work=root/'work', receipt=root/'receipt.json',
        )
        self.details = {'status': 'ok', 'database_connected': True, 'services_ready': True,
                        'version': '0.10.104', 'build_sha': self.sha}
        self.outputs = ['Nowledge Mem 0.10.104 (mac)',
                        f'nmem-server 0.10.104 (aaaaaaaaaaaa, built 1)\nnmem-build-sha:{self.sha}',
                        'nmem 0.10.104']
        patches = {
            'installed_app': {'return_value': ([root/'App'], root, {})},
            'verify_native_pair': {},
            'bundled_server': {'return_value': root/'server'},
            'installed_cli': {'return_value': root/'nmem'},
            'command': {'side_effect': self.outputs},
            'get_json': {'side_effect': lambda port, route: {'status':'ok'} if route == '/health' else self.details},
            'time.monotonic': {'side_effect': [0, 0, 181]},
            'time.sleep': {}, 'os.killpg': {}, 'subprocess.Popen': {}, 'socket.socket': {},
        }
        self.mocks = {}
        for name, options in patches.items():
            patcher = patch('verify_packaged_desktop.' + name, **options)
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)
        self.mocks['socket.socket'].return_value.__enter__.return_value.connect_ex.return_value = 1
        proc = self.mocks['subprocess.Popen'].return_value
        proc.poll.return_value = None
        proc.wait.return_value = 0
        patcher = patch.dict(os.environ, {'GITHUB_ACTIONS':'true'})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_healthy_control_writes_candidate_bound_receipt(self):
        verify(self.args)
        receipt = json.loads(self.args.receipt.read_text())
        self.assertTrue(receipt['passed'])
        self.assertEqual(receipt['source_sha'], self.sha)

    def test_pair_failure_blocks_receipt_before_launch(self):
        self.mocks['verify_native_pair'].side_effect = RuntimeError("native_parent mismatch")
        with self.assertRaisesRegex(RuntimeError, "native_parent mismatch"):
            verify(self.args)
        self.mocks['subprocess.Popen'].assert_not_called()
        self.mocks['command'].assert_not_called()
        self.assertFalse(self.args.receipt.exists())

    def test_windows_registration_mismatch_never_writes_success(self):
        self.args.platform = 'win'
        app = r'C:\fixture\Nowledge Mem\nowledge-mem.exe'
        self.mocks['installed_app'].return_value = ([app], self.args.package.parent, {})
        self.mocks['command'].side_effect = ['Nowledge Mem 0.10.104 (win)', *self.outputs[1:]]
        record = {'DisplayName':'Nowledge Mem', 'DisplayVersion':'0.10.103',
                  'InstallLocation':r'"C:\fixture\Nowledge Mem"', 'MainBinaryName':'nowledge-mem.exe'}

        def read_registration(executable, version):
            validate_windows_package_record(record, executable, version)
            return record

        with patch('verify_packaged_desktop.windows_package_registration', side_effect=read_registration) as read:
            with self.assertRaisesRegex(RuntimeError, 'version'):
                verify(self.args)
            read.assert_called_once_with(app, '0.10.104')
        self.assertFalse(self.args.receipt.exists())

    def test_not_ready_same_version_and_sha_never_writes_success(self):
        self.details.update(status='error', database_connected=False, services_ready=False)
        with self.assertRaisesRegex(RuntimeError, 'Readiness timeout'):
            verify(self.args)
        self.assertFalse(self.args.receipt.exists())
        self.mocks['installed_cli'].assert_not_called()

    def test_app_exit_never_writes_success(self):
        self.mocks['subprocess.Popen'].return_value.poll.return_value = 17
        with self.assertRaisesRegex(RuntimeError, 'App exited'):
            verify(self.args)
        self.assertFalse(self.args.receipt.exists())

    def test_probe_timeout_never_writes_success(self):
        self.mocks['command'].side_effect = subprocess.TimeoutExpired('App --version', 20)
        with self.assertRaises(subprocess.TimeoutExpired):
            verify(self.args)
        self.assertFalse(self.args.receipt.exists())

    def test_wrong_installed_cli_version_never_writes_success(self):
        self.mocks['command'].side_effect = self.outputs[:2] + ['nmem 0.10.103']
        with self.assertRaisesRegex(RuntimeError, 'version'):
            verify(self.args)
        self.assertFalse(self.args.receipt.exists())


class SourceCheckoutTests(unittest.TestCase):
    def test_source_checkout_requires_the_exact_tag_and_head(self):
        from verify_packaged_desktop import command, verify_source_checkout

        release_tag = "v0.10.123-rc2"
        with tempfile.TemporaryDirectory() as directory:
            checkout = Path(directory)
            def git(*args):
                return command(["git", "-C", checkout, *args])

            git("init", "-q")
            git("config", "user.email", "release-test@example.invalid")
            git("config", "user.name", "Release Test")
            git("commit", "--allow-empty", "-qm", "Frozen source")
            expected = git("rev-parse", "HEAD")
            git("branch", release_tag)
            with self.assertRaises(subprocess.CalledProcessError):
                verify_source_checkout(checkout, release_tag, expected)
            git("tag", "-am", "Release candidate", release_tag)
            verify_source_checkout(checkout, release_tag, expected)
            with self.assertRaisesRegex(RuntimeError, "Mem source tag or checkout mismatch"):
                verify_source_checkout(checkout, release_tag, "a" * 40)
            git("commit", "--allow-empty", "-qm", "Unrelated source")
            with self.assertRaisesRegex(RuntimeError, "Mem source tag or checkout mismatch"):
                verify_source_checkout(checkout, release_tag, expected)


class NativePairContract(unittest.TestCase):
    def test_final_package_bytes_must_match_both_pins(self):
        import hashlib
        from verify_packaged_desktop import verify_native_pair
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            app, server = root / "app", root / "server"
            app.write_bytes(b"desktop")
            server.write_bytes(b"backend")
            manifest = root / "hawdb-build-manifest.json"
            digest = hashlib.sha256(b"desktop").hexdigest()
            for platform in ("linux-deb", "linux-rpm", "linux-appimage", "win"):
                with self.subTest(platform=platform):
                    identity = ("windows" if platform == "win" else "linux") + "-sha256:" + digest
                    parent = dict(kind="standalone", identity=identity, sha256=digest)
                    receiver = dict(compiled_identity=identity, bytes=7, sha256=hashlib.sha256(b"backend").hexdigest())
                    def check(**fields):
                        manifest.write_text(json.dumps(fields))
                        verify_native_pair(app, server, platform)
                    check(native_parent=parent, native_receiver=receiver)
                    for invalid in ({}, dict(native_parent=parent),
                                    dict(native_parent=parent, native_receiver=dict(receiver, compiled_identity="other"))):
                        with self.assertRaises(RuntimeError):
                            check(**invalid)
                    for file in (app, server):
                        original = file.read_bytes()
                        file.write_bytes(original.upper())
                        with self.assertRaises(RuntimeError):
                            check(native_parent=parent, native_receiver=receiver)
                        file.write_bytes(original)

    def setUp(self):
        import hashlib
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        root = Path(self.directory.name)
        self.app, self.server = root / "usr-bin-app", root / "server"
        self.app.write_bytes(b"desktop")
        self.server.write_bytes(b"backend")
        self.manifest = root / "hawdb-build-manifest.json"
        digest = hashlib.sha256(b"desktop").hexdigest()
        identity = "linux-sha256:" + digest
        self.parent = dict(kind="standalone", identity=identity, sha256=digest)
        self.receiver = dict(compiled_identity=identity, bytes=7, sha256=hashlib.sha256(b"backend").hexdigest())

    def check(self, app=None, platform="linux-appimage"):
        from verify_packaged_desktop import verify_native_pair
        verify_native_pair(app or self.app, self.server, platform)

    def write(self, **fields):
        self.manifest.write_text(json.dumps(fields))

    def test_apprun_symlink_is_resolved_to_executable(self):
        if os.name == "nt":
            self.skipTest("symlinks need privileges on Windows")
        launcher = self.app.with_name("AppRun")
        launcher.symlink_to(self.app.name)
        self.write(native_parent=self.parent, native_receiver=self.receiver)
        self.check(launcher)
        self.app.unlink()
        with self.assertRaises(RuntimeError):
            self.check(launcher)

    def test_macos_skips_digest_pairing(self):
        for platform in ("mac", "mac_intel"):
            self.check(platform=platform)  # no manifest present

    def test_malformed_or_oversized_manifest_raises_runtime_error(self):
        valid = json.dumps(dict(native_parent=self.parent, native_receiver=self.receiver)).encode()
        self.manifest.write_bytes(valid + b" " * (1024 * 1024))  # valid JSON, only the size is wrong
        with self.assertRaisesRegex(RuntimeError, "oversized"):
            self.check()
        for raw in (b"{", b"[]", b"null", b"[" * 100000, b"\xff"):
            with self.subTest(size=len(raw)):
                self.manifest.write_bytes(raw)
                with self.assertRaises(RuntimeError):
                    self.check()

    def test_receiver_bytes_must_be_an_integer(self):
        for value in (True, 7.0, "7"):
            with self.subTest(value=value):
                self.write(native_parent=self.parent, native_receiver=dict(self.receiver, bytes=value))
                with self.assertRaises(RuntimeError):
                    self.check()


if __name__ == "__main__":
    unittest.main()
