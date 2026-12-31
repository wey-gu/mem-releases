import base64
import hashlib
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import qualify_nightly_package as qnp


class QualifyNightlyPackageTest(unittest.TestCase):
    def test_windows_authenticode_status(self):
        for status in ("NotSigned", "Valid", "HashMismatch", "NotTrusted", "UnknownError", ""):
            with self.subTest(status=status), patch.object(qnp, "command", return_value=status):
                if status in ("NotSigned", "Valid"):
                    result = qnp.verify_package_signature("win", Path("setup.exe"), None)
                    self.assertIs(result, status == "Valid")
                else:
                    with self.assertRaises(RuntimeError):
                        qnp.verify_package_signature("win", Path("setup.exe"), None)

    def test_exact_nightly_version_requires_allocated_generation(self):
        version = "0.10.145-nightly.20261225.3"
        self.assertEqual(qnp.exact_nightly_version(f"nmem {version}", "nmem", version), version)
        self.assertEqual(
            qnp.exact_nightly_version(f"nmem-server {version} (abc)\nnmem-build-sha:{'a'*40}", "nmem-server", version),
            version,
        )
        for bad in ("nmem 0.10.145", "nmem 0.10.145-rc1", "nmem 0.10.145-nightly.20261225.0", "nmem 0.10.145-nightly.20261225"):
            with self.subTest(bad=bad):
                with self.assertRaises(RuntimeError):
                    qnp.exact_nightly_version(bad, "nmem", version)

    def test_parse_observed_nightly_config_computes_key_sha256_and_rejects_bad_values(self):
        raw = bytes(range(32))
        b64 = base64.b64encode(raw).decode("ascii")
        expected_sha = hashlib.sha256(raw).hexdigest()
        parsed = qnp.parse_observed_nightly_config({
            "environment": "staging",
            "origin": "https://nightly.example.org",
            "key": b64,
        })
        self.assertEqual(parsed, {
            "environment": "staging",
            "origin": "https://nightly.example.org",
            "keySha256": expected_sha,
        })

        for bad in (
            {"environment": "dev", "origin": "https://nightly.example.org", "key": b64},
            {"environment": "staging", "origin": "http://nightly.example.org", "key": b64},
            {"environment": "staging", "origin": "https://nightly.example.org/", "key": b64},
            {"environment": "staging", "origin": "https://nightly.example.org", "key": base64.b64encode(b"short").decode()},
            {"environment": "staging", "origin": "https://nightly.example.org", "key": b64, "keySha256": "0" * 64},
            {"environment": "staging", "origin": "https://nightly.example.org"},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(RuntimeError):
                    qnp.parse_observed_nightly_config(bad)

    def test_observe_installed_nightly_config_fails_closed_when_unobservable(self):
        with tempfile.TemporaryDirectory() as tmp:
            fake_app = Path(tmp) / "fake-app.sh"
            fake_app.write_text("#!/usr/bin/env bash\nexit 2\n", encoding="utf-8")
            fake_app.chmod(0o755)
            with self.assertRaisesRegex(RuntimeError, "refusing to copy"):
                qnp.observe_installed_nightly_config([fake_app], dict(os.environ), {"status": "ok"})

            raw = bytes(range(32))
            b64 = base64.b64encode(raw).decode("ascii")
            probe_app = Path(tmp) / "probe-app.sh"
            probe_app.write_text(
                "#!/usr/bin/env bash\n"
                f'echo \'{json.dumps({"environment": "production", "origin": "https://nightly.nowledge.co", "key": b64})}\'\n',
                encoding="utf-8",
            )
            probe_app.chmod(0o755)
            observed = qnp.observe_installed_nightly_config([probe_app], dict(os.environ), {"status": "ok"})
            self.assertEqual(observed["environment"], "production")
            self.assertEqual(observed["origin"], "https://nightly.nowledge.co")
            self.assertEqual(observed["keySha256"], hashlib.sha256(raw).hexdigest())


if __name__ == "__main__":
    unittest.main()
