import unittest

from codex_updates.post import ModelPost
from codex_updates.rich import (
    RichMessageValidationError,
    estimate_block_count,
    render_rich_digest_html,
    render_rich_source_html,
    validate_rich_html,
)


class RichRenderingTests(unittest.TestCase):
    def test_render_rich_digest_uses_structural_blocks(self):
        post = ModelPost(
            title="Codex digest",
            summary="Коротко о полезных изменениях за неделю.",
            details=("Новый конфиг approvals.", "Системный прокси в конфиге."),
            note="Проверяйте alpha-сборки осторожно.",
        )

        html = render_rich_digest_html(
            post,
            footer="Codex Updates · digest",
            details_summary="Релизы",
            details_items=("rust-v0.141.0-alpha.5", "rust-v0.141.0-alpha.6"),
        )

        self.assertIn("<h2>Codex digest</h2>", html)
        self.assertIn("<ul>", html)
        self.assertIn("<details><summary>Релизы</summary>", html)
        self.assertIn("<footer>Codex Updates · digest</footer>", html)
        self.assertGreaterEqual(estimate_block_count(html), 8)

    def test_render_rich_source_adds_source_link(self):
        post = ModelPost(
            title="Community signal",
            summary="Короткий разбор полезного ролика.",
            details=("Показали рабочий сценарий.",),
            note="",
        )

        html = render_rich_source_html(post, source_url="https://t.me/example/1")

        self.assertIn("<a href=\"https://t.me/example/1\">Источник</a>", html)
        self.assertNotIn("<details>", html)

    def test_validate_rich_html_rejects_large_message(self):
        with self.assertRaises(RichMessageValidationError):
            validate_rich_html("<p>" + ("x" * 33000) + "</p>")


if __name__ == "__main__":
    unittest.main()
