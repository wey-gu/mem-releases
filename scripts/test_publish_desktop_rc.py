import json
import os
from pathlib import Path
import subprocess
import textwrap
import unittest
from unittest.mock import Mock

from publish_desktop_rc import publish
from verify_packaged_desktop import PLATFORMS


TAG = "v0.10.131-rc1"
REPO = "wey-gu/mem-releases"


class PublishDesktopRcTest(unittest.TestCase):
    def setUp(self):
        self.assets = {f"Nowledge.Mem_{platform}.bundle": f"sha256:{index:064x}"
                       for index, platform in enumerate(PLATFORMS, start=1)}
        self.draft = {"tagName": TAG, "isDraft": True, "isPrerelease": True, "assets": [
            {"name": name, "digest": digest, "state": "uploaded", "size": 42}
            for name, digest in self.assets.items()
        ]}
        self.published = dict(self.draft, isDraft=False)

    def test_qualified_draft_becomes_a_prerelease_without_latest(self):
        gh = Mock(side_effect=[json.dumps(self.draft), "", json.dumps(self.published)])
        publish(REPO, TAG, self.assets, gh)
        self.assertEqual(gh.call_args_list[1].args[0], ["release", "edit", TAG, "--repo", REPO,
                                                       "--verify-tag", "--draft=false", "--prerelease", "--latest=false"])
        self.assertEqual(gh.call_args_list[0], gh.call_args_list[2])

    def test_already_published_matching_rc_is_idempotent(self):
        gh = Mock(return_value=json.dumps(self.published))
        publish(REPO, TAG, self.assets, gh)
        gh.assert_called_once()

    def test_missing_or_replaced_or_extra_assets_refuse_publication(self):
        stale = dict(self.draft["assets"][0], digest="sha256:" + "f" * 64)
        extra = dict(self.draft["assets"][0], name="unverified.dmg")
        for assets in (self.draft["assets"][1:], [stale, *self.draft["assets"][1:]],
                       [*self.draft["assets"], extra]):
            with self.subTest(assets=assets):
                gh = Mock(return_value=json.dumps(dict(self.draft, assets=assets)))
                with self.assertRaisesRegex(RuntimeError, "differ"):
                    publish(REPO, TAG, self.assets, gh)
                gh.assert_called_once()

    def test_ga_and_incomplete_acceptance_never_call_github(self):
        gh = Mock()
        with self.assertRaisesRegex(RuntimeError, "canonical RC"):
            publish(REPO, "v0.10.131", self.assets, gh)
        with self.assertRaisesRegex(RuntimeError, "all six"):
            publish(REPO, TAG, {}, gh)
        gh.assert_not_called()

    def test_workflow_resolves_only_canonical_automatic_rcs(self):
        path = Path(__file__).resolve().parents[1] / ".github/workflows/desktop-version-e2e.yml"
        step = path.read_text().split("      - name: Require a canonical automatic RC tag\n", 1)[1]
        step = step.split("        run: |\n", 1)[1].split("      - name: Fetch the exact Mem release tag", 1)[0]
        for tag, allowed in ((TAG, True), ("v0.10.131", False), ("v0.10.131-beta1", False), ("v0.10.131-rc0", False)):
            with self.subTest(tag=tag):
                result = subprocess.run(["bash", "-c", textwrap.dedent(step)],
                                        env=dict(os.environ, RELEASE_TAG=tag), capture_output=True)
                self.assertEqual(result.returncode == 0, allowed)

    def test_success_requires_public_readback(self):
        gh = Mock(side_effect=[json.dumps(self.draft), "", json.dumps(self.draft)])
        with self.assertRaisesRegex(RuntimeError, "still a draft"):
            publish(REPO, TAG, self.assets, gh)


if __name__ == "__main__":
    unittest.main()
