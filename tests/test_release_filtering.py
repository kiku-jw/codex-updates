import unittest

from codex_updates.github import Release, filter_postable_releases, release_from_github


def sample_release(identifier, tag, published_at, prerelease=False, draft=False):
    return {
        "id": identifier,
        "tag_name": tag,
        "name": tag.replace("rust-v", ""),
        "body": "Release notes",
        "html_url": f"https://github.com/openai/codex/releases/tag/{tag}",
        "published_at": published_at,
        "created_at": published_at,
        "prerelease": prerelease,
        "draft": draft,
        "assets": [{"name": "codex-aarch64-apple-darwin.tar.gz"}],
    }


class ReleaseFilteringTests(unittest.TestCase):
    def test_release_from_github_normalizes_expected_fields(self):
        release = release_from_github(
            sample_release(
                101,
                "rust-v0.141.0-alpha.3",
                "2026-06-16T06:07:17Z",
                prerelease=True,
            )
        )

        self.assertEqual(release.identifier, "101")
        self.assertEqual(release.tag_name, "rust-v0.141.0-alpha.3")
        self.assertEqual(release.title, "0.141.0-alpha.3")
        self.assertTrue(release.prerelease)
        self.assertEqual(release.asset_names, ("codex-aarch64-apple-darwin.tar.gz",))

    def test_filter_skips_drafts_and_prereleases_when_configured(self):
        releases = [
            Release("1", "stable", "stable", "", "u1", "2026-06-16T03:00:00Z", False, False, ()),
            Release("2", "alpha", "alpha", "", "u2", "2026-06-16T02:00:00Z", True, False, ()),
            Release("3", "draft", "draft", "", "u3", "2026-06-16T01:00:00Z", False, True, ()),
        ]

        postable = filter_postable_releases(releases, include_prereleases=False)

        self.assertEqual([release.tag_name for release in postable], ["stable"])

    def test_filter_keeps_prereleases_and_sorts_oldest_first(self):
        releases = [
            Release("3", "third", "third", "", "u3", "2026-06-16T03:00:00Z", True, False, ()),
            Release("1", "first", "first", "", "u1", "2026-06-16T01:00:00Z", True, False, ()),
            Release("2", "second", "second", "", "u2", "2026-06-16T02:00:00Z", False, False, ()),
        ]

        postable = filter_postable_releases(releases, include_prereleases=True)

        self.assertEqual([release.tag_name for release in postable], ["first", "second", "third"])


if __name__ == "__main__":
    unittest.main()
