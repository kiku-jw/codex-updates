import unittest

from codex_updates.source import build_source_prompt


class SourceTests(unittest.TestCase):
    def test_source_prompt_requires_attribution_and_avoids_repost(self):
        prompt = build_source_prompt(
            "https://t.me/example/1",
            "A useful Codex video explains a new workflow.",
        )

        self.assertIn("Do not repost the source verbatim", prompt)
        self.assertIn("Do not infer specific features", prompt)
        self.assertIn("Every concrete technical noun", prompt)
        self.assertIn("https://t.me/example/1", prompt)
        self.assertIn("A useful Codex video", prompt)

    def test_source_prompt_truncates_large_input(self):
        prompt = build_source_prompt("https://example.test", "x" * 7000, max_chars=1000)

        self.assertIn("[Source text truncated for prompt size.]", prompt)
        self.assertLess(len(prompt), 2500)


if __name__ == "__main__":
    unittest.main()
