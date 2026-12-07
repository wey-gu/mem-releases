import copy
import json
import unittest
from unittest.mock import Mock

from publish_desktop_rc import publish
from verify_packaged_desktop import PLATFORMS


TAG = "v0.10.131-rc1"
REPO = "wey-gu/mem-releases"


class PublishDesktopRcTest(unittest.TestCase):
    def setUp(self):
        self.receipts = [
            {"platform": platform, "release_tag": TAG, "passed": True,
             "package": f"/tmp/Nowledge Mem_{platform}.bundle", "package_sha256": f"{index:064x}"}
            for index, platform in enumerate(PLATFORMS, start=1)
        ]
        # Windows receipts carry a native drive path.
        self.receipts[2]["package"] = r"C:\temp\Nowledge Mem_win.bundle"
        self.draft = {"tagName": TAG, "isDraft": True, "isPrerelease": True, "assets": [
            {"name": f"Nowledge.Mem_{receipt['platform']}.bundle", "state": "uploaded", "size": 42,
             "digest": f"sha256:{receipt['package_sha256']}"}
            for receipt in self.receipts
        ]}
        self.published = dict(self.draft, isDraft=False)

    def test_qualified_draft_becomes_a_prerelease_without_latest(self):
        gh = Mock(side_effect=[json.dumps(self.draft), "", json.dumps(self.published)])
        publish(REPO, TAG, self.receipts, gh)
        self.assertEqual(gh.call_args_list[1].args[0], ["release", "edit", TAG, "--repo", REPO,
                                                       "--verify-tag", "--draft=false", "--prerelease", "--latest=false"])
        self.assertEqual(gh.call_args_list[0], gh.call_args_list[2])

    def test_already_published_matching_rc_is_idempotent(self):
        gh = Mock(return_value=json.dumps(self.published))
        publish(REPO, TAG, self.receipts, gh)
        gh.assert_called_once()

    def test_missing_or_replaced_or_extra_assets_refuse_publication(self):
        stale = dict(self.draft["assets"][0], digest="sha256:" + "f" * 64)
        extra = dict(self.draft["assets"][0], name="unverified.dmg")
        for assets in (self.draft["assets"][1:], [stale, *self.draft["assets"][1:]],
                       [*self.draft["assets"], extra]):
            with self.subTest(assets=assets):
                gh = Mock(return_value=json.dumps(dict(self.draft, assets=assets)))
                with self.assertRaisesRegex(RuntimeError, "differ"):
                    publish(REPO, TAG, self.receipts, gh)
                gh.assert_called_once()

    def test_ga_and_unaccepted_packages_never_call_github(self):
        gh = Mock()
        with self.assertRaisesRegex(RuntimeError, "canonical RC"):
            publish(REPO, "v0.10.131", self.receipts, gh)
        broken = copy.deepcopy(self.receipts)
        broken[0]["passed"] = False
        with self.assertRaisesRegex(RuntimeError, "Unaccepted"):
            publish(REPO, TAG, broken, gh)
        with self.assertRaisesRegex(RuntimeError, "all six"):
            publish(REPO, TAG, self.receipts[:-1], gh)
        gh.assert_not_called()

    def test_success_requires_public_readback(self):
        gh = Mock(side_effect=[json.dumps(self.draft), "", json.dumps(self.draft)])
        with self.assertRaisesRegex(RuntimeError, "still a draft"):
            publish(REPO, TAG, self.receipts, gh)


if __name__ == "__main__":
    unittest.main()
