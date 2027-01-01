"""The Linux jobs tell a MyGo source from a Tauri one and build each its own way.

A MyGo source (nowledge-co/mem#16898) carries scripts/desktop-bundle/cli.mjs.
For it the jobs build every package from one compile with
build-linux-packages.sh; for a Tauri source they run the Tauri steps as before.
"""

import pathlib
import subprocess
import tempfile
import unittest

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[1]
MYGO = "steps.shell.outputs.kind == 'mygo'"
TAURI = "steps.shell.outputs.kind == 'tauri'"
JOBS = (
    ("release-nightly.yml", "build-linux", "Build .deb + .AppImage + .rpm (Tauri native)",
     "Build .deb + .AppImage + .rpm (MyGo desktop bundler)", "--deb --rpm --appimage"),
    ("release-desktop.yml", "build-linux-deb-appimage", "Build .deb + .AppImage (Tauri native)",
     "Build .deb + .AppImage (MyGo desktop bundler)", "--deb --appimage"),
    ("release-desktop.yml", "build-linux-vulkan", "Build .deb + .AppImage (Tauri native)",
     "Build .deb + .AppImage (MyGo desktop bundler)", "--deb --appimage"),
)


def steps(workflow, job):
    data = yaml.safe_load((ROOT / ".github/workflows" / workflow).read_text(encoding="utf-8"))
    return data["jobs"][job]["steps"]


def named(all_steps, name):
    matches = [i for i, s in enumerate(all_steps) if s.get("name") == name]
    assert len(matches) == 1, (name, matches)
    return matches[0]


class DesktopShellSplit(unittest.TestCase):
    def test_each_linux_job_detects_the_shell_before_building(self):
        for workflow, job, tauri, mygo, flags in JOBS:
            with self.subTest(job=job):
                all_steps = steps(workflow, job)
                detect = named(all_steps, "Detect desktop shell")
                self.assertEqual(all_steps[detect]["id"], "shell")
                self.assertEqual(all_steps[detect]["working-directory"], "nowledge-graph")
                self.assertIn("scripts/desktop-bundle/cli.mjs", all_steps[detect]["run"])
                tools = named(all_steps, "Install the MyGo bundler's AppImage tool")
                self.assertEqual(all_steps[tools]["if"], MYGO)
                self.assertIn("squashfs-tools", all_steps[tools]["run"])
                t, m = named(all_steps, tauri), named(all_steps, mygo)
                self.assertLess(detect, tools)
                self.assertLess(tools, t)
                self.assertLess(t, m)
                self.assertEqual(all_steps[t]["if"], TAURI)
                self.assertEqual(all_steps[m]["if"], MYGO)
                run = all_steps[m]["run"]
                # One compile for every package; no Tauri CLI, no repack.
                self.assertEqual(run.count("./scripts/build-linux-packages.sh"), 1)
                self.assertIn(f"./scripts/build-linux-packages.sh {flags}\n", run)
                for absent in ("appimagetool", "dpkg-deb -x", "tauri bundle", "tauri build"):
                    self.assertNotIn(absent, run)

    def test_detection_picks_mygo_only_when_the_bundler_is_there(self):
        run = steps("release-desktop.yml", "build-linux-deb-appimage")
        run = run[named(run, "Detect desktop shell")]["run"]
        for has_bundler, expected in ((True, "mygo"), (False, "tauri")):
            with tempfile.TemporaryDirectory() as tmp, self.subTest(has_bundler=has_bundler):
                work = pathlib.Path(tmp)
                if has_bundler:
                    (work / "scripts/desktop-bundle").mkdir(parents=True)
                    (work / "scripts/desktop-bundle/cli.mjs").write_text("")
                out = work / "out"
                subprocess.run(["bash", "-c", run], cwd=work, check=True, capture_output=True,
                               env={"GITHUB_OUTPUT": str(out), "PATH": "/usr/bin:/bin"})
                self.assertEqual(out.read_text(), f"kind={expected}\n")

    def test_nightly_uploads_whichever_path_ran(self):
        all_steps = steps("release-nightly.yml", "build-linux")
        mygo = all_steps[named(all_steps, JOBS[0][3])]
        self.assertEqual(mygo["id"], "locate_mygo")
        for kind in ("deb", "appimage", "rpm"):
            with self.subTest(kind=kind):
                upload = all_steps[named(all_steps, f"Upload Nightly build artifact (linux-{kind})")]
                self.assertEqual(upload["with"]["path"],
                                 f"${{{{ steps.locate.outputs.{kind} || steps.locate_mygo.outputs.{kind} }}}}")
                out = {"deb": "OUT_DEB", "appimage": "OUT_APP", "rpm": "OUT_RPM"}[kind]
                self.assertIn(f'./scripts/verify-linux-package.sh "${out}"', mygo["run"])

    def test_release_rpm_stays_separate_and_is_bundle_only_for_mygo(self):
        all_steps = steps("release-desktop.yml", "build-linux-deb-appimage")
        rpm = all_steps[named(all_steps, "Build, locate, and verify native .rpm (Tauri bundle)")]
        self.assertTrue(rpm["continue-on-error"])
        mygo, tauri = rpm["run"].split("else\n", 1)
        self.assertIn('if [[ "${{ steps.shell.outputs.kind }}" == "mygo" ]]; then', mygo)
        self.assertIn("node scripts/desktop-bundle/cli.mjs bundle --bundles rpm\n", mygo)
        self.assertNotIn("--config", mygo)
        self.assertIn("pnpm run tauri bundle --bundles rpm --no-binary-patching", tauri)

    def test_every_desktop_build_sets_up_go_only_for_a_mygo_source(self):
        builds = {"release-nightly.yml": ("build-macos-arm64", "build-macos-x86_64", "build-windows", "build-linux"),
                  "release-desktop.yml": ("build-macos-arm64", "build-macos-x86_64", "build-windows",
                                          "build-linux-deb-appimage", "build-windows-vulkan", "build-linux-vulkan")}
        for workflow, jobs in builds.items():
            for job in jobs:
                with self.subTest(workflow=workflow, job=job):
                    all_steps = steps(workflow, job)
                    go = all_steps[named(all_steps, "Set up Go (MyGo source only)")]
                    self.assertEqual(go["if"], "hashFiles('nowledge-graph/scripts/desktop-bundle/cli.mjs') != ''")
                    self.assertTrue(go["uses"].startswith("actions/setup-go@"))
                    for key, filename in (("go-version-file", "go.mod"), ("cache-dependency-path", "go.sum")):
                        # The nested module, when present, shadows the root module.
                        expected = ("${{ hashFiles('nowledge-graph/desktop-shell/go.mod') != '' && "
                                    f"'nowledge-graph/desktop-shell/{filename}' || '{filename}' }}}}")
                        self.assertEqual(go["with"][key], expected)
                    node = next(i for i, st in enumerate(all_steps) if str(st.get("uses", "")).startswith("actions/setup-node@"))
                    self.assertLess(node, all_steps.index(go))


if __name__ == "__main__":
    unittest.main()
