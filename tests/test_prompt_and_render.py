import json
import unittest

from codex_updates.github import Release
from codex_updates.post import ModelPost, parse_model_post, render_telegram_html
from codex_updates.prompt import build_user_prompt


class PromptAndRenderTests(unittest.TestCase):
    def test_prompt_contains_release_facts_and_language_contract(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.3",
            "0.141.0-alpha.3",
            "Fixed login and improved apply_patch.",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3",
            "2026-06-16T06:07:17Z",
            True,
            False,
            ("codex-aarch64-apple-darwin.tar.gz",),
        )

        prompt = build_user_prompt(release, max_body_chars=500)

        self.assertIn("rust-v0.141.0-alpha.3", prompt)
        self.assertIn("Russian", prompt)
        self.assertIn("Do not invent", prompt)
        self.assertIn("Fixed login", prompt)
        self.assertIn("one practical point", prompt)
        self.assertIn("1-2 short bullets", prompt)

    def test_parse_model_post_accepts_plain_or_fenced_json(self):
        payload = {
            "title": "CLI got a quieter alpha update",
            "summary": "This one is mostly about polishing the Rust CLI.",
            "details": ["Login handling changed.", "Patch flow got steadier."],
            "note": "It is an alpha release, so treat it carefully.",
        }
        raw = "```json\n" + json.dumps(payload) + "\n```"

        post = parse_model_post(raw)

        self.assertEqual(post.title, payload["title"])
        self.assertEqual(post.details, tuple(payload["details"]))

    def test_parse_model_post_caps_details_and_long_fields(self):
        payload = {
            "title": "x" * 120,
            "summary": "s" * 500,
            "details": [
                "first useful point " + ("x" * 220),
                "second useful point",
                "third point should be dropped",
                "fourth point should be dropped",
            ],
            "note": "n" * 300,
        }

        post = parse_model_post(json.dumps(payload))

        self.assertLessEqual(len(post.title), 90)
        self.assertLessEqual(len(post.summary), 320)
        self.assertEqual(len(post.details), 2)
        self.assertNotIn("third point", post.details)
        self.assertLessEqual(len(post.details[0]), 170)
        self.assertLessEqual(len(post.note), 160)

    def test_render_telegram_html_escapes_content_and_adds_link(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.3",
            "0.141.0-alpha.3",
            "",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3",
            "2026-06-16T06:07:17Z",
            True,
            False,
            (),
        )
        post = ModelPost(
            title="Fix <login> & apply_patch",
            summary="Small update for people running Codex locally.",
            details=("No markdown _noise_.", "Keeps <tags> safe."),
            note="Alpha release.",
        )

        html = render_telegram_html(release, post, channel_footer="Release notes")

        self.assertIn("&lt;login&gt; &amp; apply_patch", html)
        self.assertIn("Keeps &lt;tags&gt; safe.", html)
        self.assertIn("<a href=\"https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3\">Release notes</a>", html)
        self.assertLessEqual(len(html), 4096)

    def test_render_does_not_duplicate_russian_alpha_note(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.3",
            "0.141.0-alpha.3",
            "",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3",
            "2026-06-16T06:07:17Z",
            True,
            False,
            (),
        )
        post = ModelPost(
            title="Альфа без changelog",
            summary="Вышла предрелизная сборка Codex.",
            details=("Список изменений короткий.",),
            note="Альфа-сборка: ставить на критичную среду не стоит.",
        )

        html = render_telegram_html(release, post)

        self.assertEqual(html.count("ставить"), 1)

    def test_render_strips_repeated_release_prefix_from_model_title(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.3",
            "0.141.0-alpha.3",
            "",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3",
            "2026-06-16T06:07:17Z",
            True,
            False,
            (),
        )
        post = ModelPost(
            title="Codex 0.141.0-alpha.3: маркетплейс, плагины, shell",
            summary="Третья альфа 0.141.0 — в основном про интеграции.",
            details=(),
            note="",
        )

        html = render_telegram_html(release, post)

        self.assertIn("<b>Маркетплейс, плагины, shell</b>", html)
        self.assertNotIn("<b>Codex rust-v0.141.0-alpha.3: Codex", html)

    def test_render_release_post_limits_bullets_to_two(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.3",
            "0.141.0-alpha.3",
            "",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.3",
            "2026-06-16T06:07:17Z",
            True,
            False,
            (),
        )
        post = ModelPost(
            title="Короткое обновление",
            summary="Главное изменение объясняется коротко.",
            details=("one", "two", "three", "four"),
            note="",
        )

        html = render_telegram_html(release, post)

        self.assertIn("- one", html)
        self.assertIn("- two", html)
        self.assertNotIn("- three", html)
        self.assertNotIn("- four", html)

    def test_render_release_post_drops_internal_plumbing_bullets(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.6",
            "0.141.0-alpha.6",
            "",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.6",
            "2026-06-18T06:07:17Z",
            True,
            False,
            (),
        )
        post = ModelPost(
            title="Режим одобрения tools",
            summary="Можно заранее выбрать, как Codex спрашивает разрешение на tools.",
            details=(
                "Ключ default_tools_approval_mode задаёт дефолт для tools",
                "На Windows файловый helper теперь идёт через sandbox wrapper",
            ),
            note="Alpha-пререлиз.",
        )

        html = render_telegram_html(release, post)

        self.assertIn("default_tools_approval_mode", html)
        self.assertNotIn("sandbox wrapper", html)
        self.assertNotIn("helper", html)

    def test_render_release_post_drops_internal_plumbing_summary_sentence(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.6",
            "0.141.0-alpha.6",
            "",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.6",
            "2026-06-18T06:07:17Z",
            True,
            False,
            (),
        )
        post = ModelPost(
            title="Режим одобрения tools",
            summary=(
                "Можно заранее выбрать, как Codex спрашивает разрешение на tools. "
                "На Windows fs helper теперь идёт через sandbox wrapper."
            ),
            details=("Ключ default_tools_approval_mode задаёт дефолт для tools",),
            note="Alpha-пререлиз.",
        )

        html = render_telegram_html(release, post)

        self.assertIn("Можно заранее выбрать", html)
        self.assertNotIn("sandbox wrapper", html)
        self.assertNotIn("fs helper", html)

    def test_render_release_post_drops_redundant_key_bullet(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.6",
            "0.141.0-alpha.6",
            "",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.6",
            "2026-06-18T06:07:17Z",
            True,
            False,
            (),
        )
        post = ModelPost(
            title="Дефолт одобрения tools",
            summary="Настройка apps._default.default_tools_approval_mode задаёт дефолт одобрения tools.",
            details=("apps._default.default_tools_approval_mode задаёт поведение по умолчанию",),
            note="Alpha-пререлиз.",
        )

        html = render_telegram_html(release, post)

        self.assertIn("apps._default.default_tools_approval_mode", html)
        self.assertNotIn("- apps._default.default_tools_approval_mode", html)

    def test_render_release_post_formats_code_like_tokens(self):
        release = Release(
            "101",
            "rust-v0.141.0-alpha.6",
            "0.141.0-alpha.6",
            "",
            "https://github.com/openai/codex/releases/tag/rust-v0.141.0-alpha.6",
            "2026-06-18T06:07:17Z",
            True,
            False,
            (),
        )
        post = ModelPost(
            title="Дефолт одобрения tools",
            summary="Настройка apps._default.default_tools_approval_mode задаёт дефолт для /goal.",
            details=("Можно выставить AUTO_PUBLISH_MODE=private_draft локально.",),
            note="",
        )

        html = render_telegram_html(release, post)

        self.assertIn("<code>apps._default.default_tools_approval_mode</code>", html)
        self.assertIn("<code>/goal</code>", html)
        self.assertIn("<code>AUTO_PUBLISH_MODE=private_draft</code>", html)


if __name__ == "__main__":
    unittest.main()
