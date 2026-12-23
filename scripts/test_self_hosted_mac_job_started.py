import os
import stat
import subprocess
import tempfile
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "scripts" / "self-hosted-mac" / "job-started.sh"
# Exactly how the GitHub runner invokes a job-started hook.
RUNNER_BASH = ["bash", "--noprofile", "--norc", "-e", "-o", "pipefail"]


def run_hook(work, tmp):
    env = dict(os.environ, NMEM_RUNNER_WORK=str(work), TMPDIR=str(tmp))
    return subprocess.run(RUNNER_BASH + [str(HOOK)], env=env, capture_output=True, text=True)


class JobStartedHookTest(unittest.TestCase):
    def test_missing_workspace_never_fails_the_job(self):
        # run 51285716203: chmod on a missing path returned 1 under bash -e.
        with tempfile.TemporaryDirectory() as raw:
            result = run_hook(Path(raw) / "absent", Path(raw))
            self.assertEqual(result.returncode, 0, result.stderr)

    def test_read_only_tree_becomes_writable_and_stale_smoke_is_deleted(self):
        with tempfile.TemporaryDirectory() as raw:
            root = Path(raw)
            locked = root / "work" / "mem-releases" / "target" / "x.dSYM" / "Contents"
            locked.mkdir(parents=True)
            (locked / "f").write_text("x")
            stale = root / "tmp" / "nmem-release-smoke.old"
            fresh = root / "tmp" / "nmem-release-smoke.new"
            stale.mkdir(parents=True)
            fresh.mkdir()
            old = time.time() - 7200
            os.utime(stale, (old, old))
            for path in [locked / "f", locked, locked.parent, stale]:
                path.chmod(stat.S_IMODE(path.stat().st_mode) & ~0o222)
            result = run_hook(root / "work", root / "tmp")
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(locked.stat().st_mode & stat.S_IWUSR)
            self.assertFalse(stale.exists())
            self.assertTrue(fresh.exists())


if __name__ == "__main__":
    unittest.main()
