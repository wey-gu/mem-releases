import pathlib
import unittest
import yaml


ROOT = pathlib.Path(__file__).resolve().parents[1]
WORKFLOW_PATH = ROOT / ".github/workflows/release-nightly.yml"


def load_nightly_workflow():
    return yaml.safe_load(WORKFLOW_PATH.read_text(encoding="utf-8"))


class ReleaseNightlyWorkflowContractTest(unittest.TestCase):
    def setUp(self):
        self.workflow = load_nightly_workflow()
        self.jobs = self.workflow["jobs"]
        self.raw_text = WORKFLOW_PATH.read_text(encoding="utf-8")

    def test_scheduled_and_manual_dispatch_with_isolated_concurrency_and_least_privilege(self):
        triggers = self.workflow.get("on", self.workflow.get(True))
        self.assertEqual(set(triggers.keys()), {"workflow_dispatch", "schedule"})
        self.assertEqual(triggers["schedule"], [{"cron": "0 4,16 * * *"}])
        self.assertEqual(triggers["workflow_dispatch"]["inputs"]["source_ref"]["default"], "main")
        inputs = triggers["workflow_dispatch"]["inputs"]
        self.assertEqual(inputs["environment"]["default"], "staging")
        self.assertEqual(inputs["environment"]["options"], ["staging", "production"])
        self.assertIs(inputs["publish"]["default"], False)
        self.assertEqual(self.workflow["concurrency"]["group"], "release-nightly-${{ github.event_name == 'schedule' && 'production' || inputs.environment }}")
        self.assertFalse(self.workflow["concurrency"]["cancel-in-progress"])
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})

    def test_scheduled_source_and_environment(self):
        checkout = next(
            step for step in self.jobs["prepare"]["steps"]
            if step.get("with", {}).get("repository") == "nowledge-co/mem"
        )
        self.assertEqual(checkout["with"]["ref"], "${{ inputs.source_ref || 'main' }}")
        for name in ("prepare", "sign", "publish"):
            environments = [
                step["env"]["NMEM_NIGHTLY_ENVIRONMENT"]
                for step in self.jobs[name]["steps"]
                if "NMEM_NIGHTLY_ENVIRONMENT" in step.get("env", {})
            ]
            self.assertTrue(environments, name)
            self.assertEqual(set(environments), {
                "${{ github.event_name == 'schedule' && 'production' || inputs.environment }}"
            })

    def test_zero_stable_rc_apt_or_github_release_side_effects(self):
        forbidden = (
            "R2_BUCKET_NAME",
            "secrets.R2_ACCESS_KEY_ID",
            "secrets.R2_SECRET_ACCESS_KEY",
            "GPG_PRIVATE_KEY",
            "upload-package.cjs",
            "update-apt-repo.cjs",
            "gh release",
            "release-publish",
            "desktop-update-production",
            "promote-rc-to-ga",
            "mem-backbone",
        )
        for marker in forbidden:
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.raw_text)

    def test_strict_privilege_separation_between_controller_builders_qualify_and_signer(self):
        self.assertEqual(self.jobs["prepare"]["environment"], "nightly-${{ github.event_name == 'schedule' && 'production' || inputs.environment }}-controller")
        self.assertEqual(self.jobs["publish"]["environment"], "nightly-${{ github.event_name == 'schedule' && 'production' || inputs.environment }}-controller")
        self.assertEqual(self.jobs["sign"]["environment"], "nightly-${{ github.event_name == 'schedule' && 'production' || inputs.environment }}-signer")

        # Builders and qualification jobs must never enter a Nightly GitHub Environment
        # or reference controller/signer/inbox secrets.
        unprivileged = (
            "build-macos-arm64",
            "build-macos-x86_64",
            "build-windows",
            "build-linux",
            "qualify-platform",
            "qualify",
        )
        restricted_secrets = (
            "NMEM_PRODUCER_KEY_PEM",
            "NMEM_CONTROL_URL",
            "NMEM_NIGHTLY_SIGNING_KEY_PEM",
            "NIGHTLY_INBOX_R2_ACCESS_KEY_ID",
            "NIGHTLY_INBOX_R2_SECRET_ACCESS_KEY",
        )
        for job_name in unprivileged:
            job = self.jobs[job_name]
            self.assertNotIn("environment", job, job_name)
            serialized = yaml.safe_dump(job)
            for secret in restricted_secrets:
                self.assertNotIn(secret, serialized, f"{job_name} leaked {secret}")

        # Controller jobs must never receive the manifest signing key.
        for controller_job in ("prepare", "publish"):
            serialized = yaml.safe_dump(self.jobs[controller_job])
            self.assertNotIn("NMEM_NIGHTLY_SIGNING_KEY_PEM", serialized)
            self.assertNotIn("NMEM_NIGHTLY_SIGNING_KEY_FILE", serialized)

        # Signer job must never check out candidate source or see controller/R2 secrets.
        sign_yaml = yaml.safe_dump(self.jobs["sign"])
        self.assertNotIn("nowledge-co/mem", sign_yaml)
        for secret in ("NMEM_PRODUCER_KEY_PEM", "NMEM_CONTROL_URL",
                       "NIGHTLY_INBOX_R2_ACCESS_KEY_ID", "NIGHTLY_INBOX_R2_SECRET_ACCESS_KEY"):
            self.assertNotIn(secret, sign_yaml)
        sign_step = next(s for s in self.jobs["sign"]["steps"] if s.get("name") == "Sign approved Nightly manifest")
        self.assertEqual(
            sign_step["env"]["NMEM_APPROVED_MANIFEST_SHA256"],
            "${{ needs.qualify.outputs.approved_manifest_sha256 }}",
        )
        self.assertIn("node scripts/nightly-manifest.mjs sign manifest/manifest.json", sign_step["run"])

    def test_builders_inject_all_seven_nightly_env_vars_and_empty_rc_version(self):
        expected_env = {
            "NMEM_DESKTOP_RC_VERSION": "",
            "NMEM_RELEASE_SOURCE": "${{ needs.prepare.outputs.nmem_release_source }}",
            "NMEM_PRODUCER_EPOCH": "${{ needs.prepare.outputs.nmem_producer_epoch }}",
            "NMEM_RELEASE_CHANNEL": "${{ needs.prepare.outputs.nmem_release_channel }}",
            "NMEM_NIGHTLY_ENVIRONMENT": "${{ needs.prepare.outputs.nmem_nightly_environment }}",
            "NMEM_NIGHTLY_ORIGIN": "${{ needs.prepare.outputs.nmem_nightly_origin }}",
            "NMEM_NIGHTLY_KEY": "${{ needs.prepare.outputs.nmem_nightly_key }}",
            "NMEM_NIGHTLY_VERSION": "${{ needs.prepare.outputs.nmem_nightly_version }}",
        }
        for job_name in ("build-macos-arm64", "build-macos-x86_64", "build-windows", "build-linux"):
            env = self.jobs[job_name]["env"]
            for key, value in expected_env.items():
                self.assertEqual(env.get(key), value, f"{job_name}: {key}")

    def test_qualify_covers_all_six_platforms_and_gates_sign_and_publish(self):
        matrix = self.jobs["qualify-platform"]["strategy"]["matrix"]["include"]
        platforms = [item["platform"] for item in matrix]
        self.assertEqual(
            set(platforms),
            {"mac", "mac_intel", "win", "linux-appimage", "linux-deb", "linux-rpm"},
        )
        self.assertEqual(self.jobs["sign"]["if"], "${{ github.event_name == 'schedule' || inputs.publish == true }}")
        self.assertEqual(self.jobs["publish"]["if"], "${{ github.event_name == 'schedule' || inputs.publish == true }}")
        self.assertEqual(self.jobs["sign"]["needs"], ["qualify"])
        self.assertEqual(self.jobs["publish"]["needs"], ["prepare", "qualify", "sign"])

    def test_final_dmg_is_notarized_before_upload_on_both_architectures(self):
        for arch in ("arm64", "x86_64"):
            steps = self.jobs[f"build-macos-{arch}"]["steps"]
            index = next(i for i, step in enumerate(steps) if step.get("id") == "locate")
            notarize = steps[index + 1]
            self.assertEqual(notarize["env"]["DMG"], "${{ steps.locate.outputs.dmg }}")
            self.assertIn('codesign --force --timestamp --sign "$APPLE_SIGNING_IDENTITY" "$DMG"', notarize["run"])
            self.assertIn('xcrun notarytool submit "$DMG"', notarize["run"])
            self.assertIn('.status == "Accepted"', notarize["run"])
            self.assertIn('xcrun stapler staple "$DMG"', notarize["run"])
            self.assertIn('xcrun stapler validate "$DMG"', notarize["run"])
            self.assertEqual(steps[index + 2]["with"]["path"], notarize["env"]["DMG"])

    def test_native_qualification_uses_a_display_and_installed_rpm_database(self):
        steps = {s.get("name"): s for s in self.jobs["qualify-platform"]["steps"]}
        native = steps["Independently qualify Nightly package"]
        self.assertEqual(native["if"], "matrix.platform != 'linux-rpm'")
        self.assertIn("args=(--candidate", native["run"])
        self.assertNotIn("app_args=()", native["run"])
        self.assertIn("dbus-run-session -- xvfb-run -a python scripts/qualify_nightly_package.py", native["run"])
        rpm = steps["Install and qualify the original RPM on Fedora"]
        self.assertEqual(rpm["if"], "matrix.platform == 'linux-rpm'")
        self.assertIn("fedora:44", rpm["run"])
        self.assertIn("dnf -y install", rpm["run"])
        self.assertIn("runuser -u acceptance -- dbus-run-session -- xvfb-run", rpm["run"])
        self.assertIn("receipt-linux-rpm.json", rpm["run"])
        self.assertNotIn("--nodeps", rpm["run"])

    def test_publish_step_order_and_key_cleanup(self):
        steps = self.jobs["publish"]["steps"]
        names = [step.get("name", "") for step in steps]
        verify_idx = names.index("Verify detached signature before any remote write")
        upload_idx = names.index("Upload verified six-platform packages to Nightly R2 inbox")
        publish_idx = names.index("Stage and publish manifest via private Nightly controller")
        cleanup_idx = names.index("Remove producer request key")
        readback_idx = names.index("Read back signed /latest and verify all six downloads")
        upload = steps[upload_idx]
        self.assertIn("signature/signature.base64", upload["run"])
        self.assertIn("NMEM_CONTROL_URL", upload["env"])
        self.assertIn("NMEM_PRODUCER_KEY_PEM", upload["env"])
        self.assertNotIn("NIGHTLY_INBOX_R2_", yaml.safe_dump(self.jobs["publish"]))
        self.assertLess(verify_idx, upload_idx)
        self.assertLess(upload_idx, publish_idx)
        self.assertLess(publish_idx, cleanup_idx)
        self.assertLess(cleanup_idx, readback_idx)
        self.assertEqual(steps[cleanup_idx]["if"], "always()")

        # Verify signing key and prepare producer key are also cleaned up under if: always().
        for job_name, step_name in (
            ("prepare", "Remove producer request key"),
            ("sign", "Remove signing key"),
        ):
            cleanup = next(s for s in self.jobs[job_name]["steps"] if s.get("name") == step_name)
            self.assertEqual(cleanup["if"], "always()", job_name)


if __name__ == "__main__":
    unittest.main()
