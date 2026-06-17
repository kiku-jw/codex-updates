import unittest

from codex_updates.digest import build_digest_prompt
from codex_updates.enrichment import assess_interest, compare_from_github
from codex_updates.github import Release


class DigestTests(unittest.TestCase):
    def test_digest_prompt_is_compact_and_practical(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.3",
            "0.141.0-alpha.3",
            "Release 0.141.0-alpha.3",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3",
            "2026-06-16T06:07:17Z",
            True,
            False,
            (),
        )
        context = compare_from_github(
            "old",
            "new",
            {
                "html_url": "https://github.com/openai/codex/compare/old...new",
                "commits": [
                    {"sha": "abc", "commit": {"message": "Add interruptible sleep tool (#28429)", "author": {"name": "a"}}},
                    {"sha": "def", "commit": {"message": "Update plugin marketplace auth (#28430)", "author": {"name": "b"}}},
                ],
                "files": [{"filename": "codex-rs/core/src/tools/sleep.rs"}],
            },
        )
        assessment = assess_interest(release, context)

        prompt = build_digest_prompt([(release, context, assessment)])

        self.assertIn("Do not write a changelog wall", prompt)
        self.assertIn("interruptible sleep", prompt)
        self.assertIn("plugin marketplace", prompt)
        self.assertLess(len(prompt), 5000)


if __name__ == "__main__":
    unittest.main()
