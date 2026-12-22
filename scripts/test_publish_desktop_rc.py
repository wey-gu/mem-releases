import json
import unittest
from unittest.mock import Mock

from publish_desktop_rc import publish, validate_verifier
from verify_packaged_desktop import PLATFORMS


TAG = "v0.10.131-rc1"
SHA = "a" * 40
REPO = "wey-gu/mem-releases"


class PublishDesktopRcTest(unittest.TestCase):
    def setUp(self):
        self.assets = {f"Nowledge.Mem_{platform}.bundle": f"sha256:{index:064x}"
                       for index, platform in enumerate(PLATFORMS, start=1)}
        self.draft = {"databaseId": 42, "tagName": TAG, "isDraft": True, "isPrerelease": True, "assets": [
            {"name": name, "digest": digest, "state": "uploaded", "size": 42}
            for name, digest in self.assets.items()
        ]}
        self.published = dict(self.draft, isDraft=False)

    def test_qualified_draft_becomes_a_prerelease_without_latest(self):
        gh = Mock(side_effect=[json.dumps(self.draft), "", json.dumps(self.published)])
        publish(REPO, TAG, self.assets, SHA, gh)
        patch = gh.call_args_list[1].args[0]
        for value in ("PATCH", f"repos/{REPO}/releases/42", "draft=false", "prerelease=true",
                      "make_latest=false", f"target_commitish={SHA}"):
            self.assertIn(value, patch)
        self.assertEqual(gh.call_args_list[0], gh.call_args_list[2])

    def test_already_published_matching_rc_is_idempotent(self):
        gh = Mock(return_value=json.dumps(self.published))
        publish(REPO, TAG, self.assets, SHA, gh)
        gh.assert_called_once()

    def test_missing_or_replaced_or_extra_assets_refuse_publication(self):
        stale = dict(self.draft["assets"][0], digest="sha256:" + "f" * 64)
        extra = dict(self.draft["assets"][0], name="unverified.dmg")
        for assets in (self.draft["assets"][1:], [stale, *self.draft["assets"][1:]],
                       [*self.draft["assets"], extra]):
            with self.subTest(assets=assets):
                gh = Mock(return_value=json.dumps(dict(self.draft, assets=assets)))
                with self.assertRaisesRegex(RuntimeError, "differ"):
                    publish(REPO, TAG, self.assets, SHA, gh)
                gh.assert_called_once()

    def test_ga_and_incomplete_acceptance_never_call_github(self):
        gh = Mock()
        with self.assertRaisesRegex(RuntimeError, "canonical RC"):
            publish(REPO, "v0.10.131", self.assets, SHA, gh)
        with self.assertRaisesRegex(RuntimeError, "all six"):
            publish(REPO, TAG, {}, SHA, gh)
        gh.assert_not_called()

    def test_only_trusted_successful_verifier(self):
        run = dict(event="workflow_dispatch", path=".github/workflows/desktop-version-e2e.yml",
                   head_repository={"full_name": REPO}, conclusion="success", status="completed",
                   head_branch="main", head_sha=SHA)
        validate_verifier(REPO, run, TAG)
        for change in (dict(event="pull_request"), dict(path="other.yml"), dict(conclusion="failure"),
                       dict(head_repository={"full_name": "other/repo"}), dict(head_branch="feature")):
            with self.subTest(change=change), self.assertRaises(RuntimeError):
                validate_verifier(REPO, dict(run, **change), TAG)

    def test_success_requires_public_readback(self):
        gh = Mock(side_effect=[json.dumps(self.draft), "", json.dumps(self.draft)])
        with self.assertRaisesRegex(RuntimeError, "still a draft"):
            publish(REPO, TAG, self.assets, SHA, gh)


if __name__ == "__main__":
    unittest.main()
