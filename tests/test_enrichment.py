import unittest

from codex_updates.enrichment import assess_interest, compare_from_github
from codex_updates.github import Release
from codex_updates.prompt import build_user_prompt


def release(body, prerelease=True):
    return Release(
        "101",
        "rust-v0.141.0-alpha.3",
        "0.141.0-alpha.3",
        body,
        "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3",
        "2026-06-16T06:07:17Z",
        prerelease,
        False,
        (),
    )


class EnrichmentTests(unittest.TestCase):
    def test_compare_from_github_extracts_pr_numbers_and_changed_areas(self):
        payload = {
            "html_url": "https://github.com/openai/codex/compare/a...b",
            "status": "diverged",
            "ahead_by": 3,
            "total_commits": 3,
            "commits": [
                {"sha": "08901fc8abcdef", "commit": {"message": "[codex] Add interruptible sleep tool (#28429)", "author": {"name": "pakrym-oai"}}},
                {"sha": "1e015884abcdef", "commit": {"message": "[codex] Use local environment for user shell commands (#28163)", "author": {"name": "pakrym-oai"}}},
                {"sha": "309b5b46abcdef", "commit": {"message": "Release 0.141.0-alpha.3", "author": {"name": "pakrym-oai"}}},
            ],
            "files": [
                {"filename": "codex-rs/app-server-protocol/schema/json/ServerRequest.json"},
                {"filename": "codex-rs/core/src/tools/sleep.rs"},
                {"filename": ".github/workflows/rust-ci.yml"},
            ],
        }

        context = compare_from_github("old", "new", payload)

        self.assertEqual(context.previous_tag, "old")
        self.assertEqual(context.current_tag, "new")
        self.assertEqual(context.pr_numbers, (28429, 28163))
        self.assertIn("codex-rs/app-server-protocol", context.changed_areas)
        self.assertIn("codex-rs/core", context.changed_areas)
        self.assertIn(".github/workflows", context.changed_areas)

    def test_interest_favors_practical_workflow_features(self):
        body = "## New Features\n- Added `/usage` views for token activity.\n- `/goal` now preserves pasted blocks."
        context = compare_from_github(
            "rust-v0.139.0",
            "rust-v0.140.0",
            {
                "html_url": "https://github.com/openai/codex/compare/rust-v0.139.0...rust-v0.140.0",
                "commits": [
                    {"sha": "abc", "commit": {"message": "Added /usage views (#27925)", "author": {"name": "a"}}},
                    {"sha": "def", "commit": {"message": "Support long raw TUI goal objectives (#27508)", "author": {"name": "b"}}},
                ],
                "files": [{"filename": "codex-rs/tui/src/usage.rs"}],
            },
        )

        assessment = assess_interest(release(body, prerelease=False), context)

        self.assertGreaterEqual(assessment.score, 5)
        self.assertFalse(assessment.should_skip)
        self.assertIn("usage/context visibility", assessment.angles)
        self.assertIn("goal workflow", assessment.angles)

    def test_interest_skips_test_only_alpha(self):
        context = compare_from_github(
            "rust-v0.141.0-alpha.1",
            "rust-v0.141.0-alpha.2",
            {
                "html_url": "https://github.com/openai/codex/compare/a...b",
                "commits": [
                    {"sha": "abc", "commit": {"message": "Use expect in integration tests (#28441)", "author": {"name": "a"}}},
                    {"sha": "def", "commit": {"message": "Run core integration tests against Wine-backed Windows executor (#28401)", "author": {"name": "b"}}},
                    {"sha": "ghi", "commit": {"message": "Release 0.141.0-alpha.2", "author": {"name": "c"}}},
                ],
                "files": [
                    {"filename": ".github/workflows/rust-ci-full-nextest-platform.yml"},
                    {"filename": "bazel/rules/testing/wine/wine.bzl"},
                ],
            },
        )

        assessment = assess_interest(release("Release 0.141.0-alpha.2"), context, min_score=3)

        self.assertLess(assessment.score, 3)
        self.assertTrue(assessment.should_skip)
        self.assertIn("low practical signal", assessment.skip_reason)

    def test_prompt_includes_editorial_brief_not_changelog_dump(self):
        context = compare_from_github(
            "rust-v0.140.0-alpha.2",
            "rust-v0.140.0-alpha.3",
            {
                "html_url": "https://github.com/openai/codex/compare/a...b",
                "commits": [
                    {"sha": "abc", "commit": {"message": "Add interruptible sleep tool (#28429)", "author": {"name": "a"}}},
                ],
                "files": [{"filename": "codex-rs/core/src/tools/sleep.rs"}],
            },
        )
        assessment = assess_interest(release("Release 0.141.0-alpha.3"), context)

        prompt = build_user_prompt(release("Release 0.141.0-alpha.3"), 500, context, assessment)

        self.assertIn("editorial_brief", prompt)
        self.assertIn("Do not write a changelog dump", prompt)
        self.assertIn("practical work", prompt)
        self.assertIn("interruptible sleep", prompt)

    def test_prompt_limits_enrichment_payload_for_composer_latency(self):
        commits = []
        files = []
        for index in range(15):
            commits.append(
                {
                    "sha": f"abc{index}",
                    "commit": {
                        "message": f"Useful workflow change {index} (#28{index:03d})",
                        "author": {"name": "a"},
                    },
                }
            )
            files.append({"filename": f"codex-rs/area-{index}/src/file.rs"})
        context = compare_from_github(
            "old",
            "new",
            {"html_url": "https://github.com/openai/codex/compare/old...new", "commits": commits, "files": files},
        )
        long_release = release("## New Features\n" + ("Added practical workflow details.\n" * 200), prerelease=False)
        assessment = assess_interest(long_release, context)

        prompt = build_user_prompt(long_release, 1000, context, assessment)

        self.assertLess(len(prompt), 6500)
        self.assertIn("Useful workflow change 0", prompt)
        self.assertNotIn("Useful workflow change 8", prompt)
        self.assertNotIn("codex-rs/area-8", prompt)

    def test_prompt_summarizes_large_asset_lists(self):
        noisy_release = Release(
            "101",
            "rust-v0.141.0-alpha.3",
            "0.141.0-alpha.3",
            "Release 0.141.0-alpha.3",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3",
            "2026-06-16T06:07:17Z",
            True,
            False,
            tuple(f"codex-large-artifact-{index}.tar.gz" for index in range(50)),
        )

        prompt = build_user_prompt(noisy_release, 500)

        self.assertIn('"asset_count": 50', prompt)
        self.assertIn("codex-large-artifact-0.tar.gz", prompt)
        self.assertNotIn("codex-large-artifact-12.tar.gz", prompt)


if __name__ == "__main__":
    unittest.main()
