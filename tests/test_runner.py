import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

from codex_updates.config import Config
from codex_updates.github import Release
from codex_updates.runner import Poller
from codex_updates.state import StateStore


class FakeGitHubClient:
    def __init__(self, releases):
        self.releases = releases

    def fetch_releases(self):
        return self.releases


class FakeGenerator:
    def __init__(self):
        self.generated = []

    def generate(self, release, enrichment=None, assessment=None):
        self.generated.append(release.identifier)
        return {
            "title": "A practical Codex update",
            "summary": "Codex changed in a small but useful way.",
            "details": ["The release has notes.", "The channel post stays short."],
            "note": "",
        }

    def generate_digest(self, items):
        return {
            "title": "A practical Codex digest",
            "summary": "Recent Codex changes are worth a quick look.",
            "details": ["One useful release signal.", "The digest stays short."],
            "note": "",
        }

    def generate_source(self, url, text):
        return {
            "title": "A community Codex signal",
            "summary": "A source shared a useful Codex workflow.",
            "details": ["Attribution remains through the link.", "The draft avoids full reposting."],
            "note": "",
        }


class FailingGenerator:
    def generate(self, release, enrichment=None, assessment=None):
        raise TimeoutError("model timed out")


class FakeTelegramClient:
    def __init__(self, fail_private=False):
        self.sent = []
        self.sent_to_chat_ids = []
        self.rich_sent_to_chat_ids = []
        self.fail_private = fail_private

    def send_message(self, text):
        self.sent.append(text)
        return {"ok": True, "result": {"message_id": 1}}

    def send_message_to_chat_ids(self, text, chat_ids):
        if self.fail_private:
            raise RuntimeError("Telegram sendMessage failed HTTP 403")
        self.sent_to_chat_ids.append((text, chat_ids))
        return {"ok": True, "sent_count": len(chat_ids), "results": []}

    def send_rich_message_to_chat_ids(self, html, chat_ids):
        if self.fail_private:
            raise RuntimeError("Telegram sendRichMessage failed HTTP 403")
        self.rich_sent_to_chat_ids.append((html, chat_ids))
        return {"ok": True, "sent_count": len(chat_ids), "results": []}


class FakeCompareGitHubClient(FakeGitHubClient):
    def __init__(self, releases, compare_payload):
        super().__init__(releases)
        self.compare_payload = compare_payload
        self.compare_calls = []

    def fetch_compare(self, previous_tag, current_tag):
        self.compare_calls.append((previous_tag, current_tag))
        from codex_updates.enrichment import compare_from_github

        return compare_from_github(previous_tag, current_tag, self.compare_payload)


def test_config(state_path, post_on_first_run=False):
    return Config(
        github_owner="openai",
        github_repo="codex",
        github_token="",
        include_prereleases=True,
        github_per_page=10,
        max_releases_per_check=5,
        state_db_path=state_path,
        post_on_first_run=post_on_first_run,
        poll_interval_seconds=60,
        omniroute_base_url="http://localhost:20128/v1",
        omniroute_api_key="",
        omniroute_model="composer-2.5",
        request_timeout_seconds=5,
        max_release_body_chars=1000,
        min_interest_score=3,
        enable_compare_enrichment=True,
        auto_publish_mode="public",
        telegram_bot_token="",
        telegram_chat_id="@codex_updates",
        telegram_mirror_chat_ids=(),
        telegram_disable_link_preview=False,
    )


class RunnerTests(unittest.TestCase):
    def test_first_check_dry_run_does_not_mutate_state(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.3", "alpha", "", "https://example.test/r", "2026-06-16T01:00:00Z", True, False, ())
            state = StateStore(state_path)
            generator = FakeGenerator()
            telegram = FakeTelegramClient()
            poller = Poller(test_config(state_path), FakeGitHubClient([release]), generator, telegram, state)

            result = poller.check(dry_run=True)

            self.assertEqual(result.posted_count, 0)
            self.assertEqual(result.skipped_first_run_count, 1)
            self.assertFalse(state.is_seen("101"))
            self.assertFalse(state.is_initialized())
            self.assertEqual(generator.generated, [])
            self.assertEqual(telegram.sent, [])

    def test_check_does_not_crash_when_generation_fails(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.3", "alpha", "## New Features\nAdded `/usage` views.", "https://example.test/r", "2026-06-16T01:00:00Z", False, False, ())
            state = StateStore(state_path)
            state.mark_initialized()
            telegram = FakeTelegramClient()
            poller = Poller(test_config(state_path), FakeGitHubClient([release]), FailingGenerator(), telegram, state)

            output = StringIO()
            with redirect_stdout(output):
                result = poller.check(dry_run=False)

            self.assertEqual(result.posted_count, 0)
            self.assertEqual(result.generation_failed_count, 1)
            self.assertIn("generation_failed", output.getvalue())
            self.assertFalse(state.is_seen("101"))
            self.assertEqual(telegram.sent, [])

    def test_first_check_bootstraps_without_posting_when_disabled(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.3", "alpha", "", "https://example.test/r", "2026-06-16T01:00:00Z", True, False, ())
            state = StateStore(state_path)
            generator = FakeGenerator()
            telegram = FakeTelegramClient()
            poller = Poller(test_config(state_path), FakeGitHubClient([release]), generator, telegram, state)

            result = poller.check(dry_run=False)

            self.assertEqual(result.posted_count, 0)
            self.assertEqual(result.skipped_first_run_count, 1)
            self.assertTrue(state.is_seen("101"))
            self.assertTrue(state.is_initialized())
            self.assertEqual(generator.generated, [])
            self.assertEqual(telegram.sent, [])

    def test_check_posts_unseen_releases_oldest_first_in_dry_run(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            old_release = Release("101", "old", "old", "## New Features\nAdded `/usage` views.", "https://example.test/old", "2026-06-16T01:00:00Z", False, False, ())
            new_release = Release("102", "new", "new", "## New Features\n`/goal` preserves pasted blocks.", "https://example.test/new", "2026-06-16T02:00:00Z", False, False, ())
            state = StateStore(state_path)
            state.mark_initialized()
            generator = FakeGenerator()
            telegram = FakeTelegramClient()
            poller = Poller(test_config(state_path), FakeGitHubClient([new_release, old_release]), generator, telegram, state)

            result = poller.check(dry_run=True)

            self.assertEqual(result.posted_count, 0)
            self.assertEqual(result.dry_run_count, 2)
            self.assertEqual(generator.generated, ["101", "102"])
            self.assertEqual(telegram.sent, [])
            self.assertFalse(state.is_seen("101"))
            self.assertFalse(state.is_seen("102"))

    def test_check_marks_low_interest_release_seen_without_posting(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            previous_release = Release("100", "rust-v0.141.0-alpha.1", "old", "", "https://example.test/old", "2026-06-16T01:00:00Z", True, False, ())
            boring_release = Release("101", "rust-v0.141.0-alpha.2", "boring", "Release 0.141.0-alpha.2", "https://example.test/new", "2026-06-16T02:00:00Z", True, False, ())
            state = StateStore(state_path)
            state.mark_initialized()
            state.mark_seen(previous_release.identifier, previous_release.tag_name)
            generator = FakeGenerator()
            telegram = FakeTelegramClient()
            github = FakeCompareGitHubClient(
                [boring_release, previous_release],
                {
                    "html_url": "https://github.com/openai/codex/compare/a...b",
                    "commits": [
                        {"sha": "abc", "commit": {"message": "Use expect in integration tests (#28441)", "author": {"name": "a"}}},
                        {"sha": "def", "commit": {"message": "Release 0.141.0-alpha.2", "author": {"name": "b"}}},
                    ],
                    "files": [{"filename": ".github/workflows/rust-ci.yml"}],
                },
            )
            poller = Poller(test_config(state_path), github, generator, telegram, state)

            result = poller.check(dry_run=False)

            self.assertEqual(result.posted_count, 0)
            self.assertEqual(result.skipped_low_interest_count, 1)
            self.assertTrue(state.is_seen("101"))
            self.assertEqual(generator.generated, [])
            self.assertEqual(telegram.sent, [])

    def test_publish_latest_dry_run_renders_seen_release_without_sending(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.3", "alpha", "## New Features\nAdded `/usage` views.", "https://example.test/r", "2026-06-16T01:00:00Z", False, False, ())
            state = StateStore(state_path)
            state.mark_initialized()
            state.mark_seen(release.identifier, release.tag_name)
            generator = FakeGenerator()
            telegram = FakeTelegramClient()
            poller = Poller(test_config(state_path), FakeGitHubClient([release]), generator, telegram, state)

            result = poller.publish_release(dry_run=True)

            self.assertEqual(result.status, "dry_run")
            self.assertEqual(result.release_tag, "rust-v0.141.0-alpha.3")
            self.assertIn("A practical Codex update", result.text)
            self.assertEqual(telegram.sent, [])

    def test_draft_latest_sends_to_private_and_stores_draft(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.3", "alpha", "## New Features\nAdded `/usage` views.", "https://example.test/r", "2026-06-16T01:00:00Z", False, False, ())
            state = StateStore(state_path)
            config = test_config(state_path)
            config = Config(**{**config.__dict__, "telegram_mirror_chat_ids": ("-100private",)})
            telegram = FakeTelegramClient()
            poller = Poller(config, FakeGitHubClient([release]), FakeGenerator(), telegram, state)

            result = poller.publish_release(dry_run=False, private_only=True)

            self.assertEqual(result.status, "draft_sent")
            self.assertEqual(result.draft_id, 1)
            self.assertEqual(telegram.sent, [])
            self.assertEqual(telegram.sent_to_chat_ids[0][1], ("-100private",))
            self.assertEqual(state.get_draft(1).tag_name, "rust-v0.141.0-alpha.3")
            self.assertEqual(state.recent_events()[0].event_type, "draft_sent")

    def test_publish_draft_sends_stored_text_and_marks_release_seen(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            state = StateStore(state_path)
            draft_id = state.create_draft(
                kind="release",
                text="<b>Stored post</b>",
                release_identifier="101",
                tag_name="rust-v0.141.0-alpha.3",
                title="alpha",
            )
            telegram = FakeTelegramClient()
            poller = Poller(test_config(state_path), FakeGitHubClient([]), FakeGenerator(), telegram, state)

            result = poller.publish_draft(draft_id, dry_run=False)

            self.assertEqual(result.status, "draft_published")
            self.assertEqual(telegram.sent, ["<b>Stored post</b>"])
            self.assertEqual(state.get_draft(draft_id).status, "published")
            self.assertTrue(state.is_seen("101"))
            self.assertEqual(state.recent_events()[0].event_type, "draft_published")

    def test_digest_send_private_stores_digest_draft(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.3", "alpha", "## New Features\nAdded `/usage` views.", "https://example.test/r", "2026-06-16T01:00:00Z", False, False, ())
            config = test_config(state_path)
            config = Config(**{**config.__dict__, "telegram_mirror_chat_ids": ("-100private",)})
            state = StateStore(state_path)
            telegram = FakeTelegramClient()
            poller = Poller(config, FakeGitHubClient([release]), FakeGenerator(), telegram, state)

            result = poller.digest(dry_run=False, send_private=True)

            self.assertEqual(result.status, "digest_draft_sent")
            self.assertEqual(state.get_draft(result.draft_id).kind, "digest")
            self.assertEqual(telegram.sent, [])
            self.assertEqual(telegram.sent_to_chat_ids[0][1], ("-100private",))

    def test_digest_rich_send_private_uses_rich_message_sender(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.3", "alpha", "## New Features\nAdded `/usage` views.", "https://example.test/r", "2026-06-16T01:00:00Z", False, False, ())
            config = test_config(state_path)
            config = Config(**{**config.__dict__, "telegram_mirror_chat_ids": ("-100private",)})
            state = StateStore(state_path)
            telegram = FakeTelegramClient()
            poller = Poller(config, FakeGitHubClient([release]), FakeGenerator(), telegram, state)

            result = poller.digest(dry_run=False, send_private=True, rich=True)

            self.assertEqual(result.status, "digest_draft_sent")
            self.assertIn("<h2>", result.text)
            self.assertEqual(state.get_draft(result.draft_id).kind, "digest")
            self.assertEqual(telegram.sent_to_chat_ids, [])
            self.assertEqual(telegram.rich_sent_to_chat_ids[0][1], ("-100private",))

    def test_source_send_private_stores_source_draft(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            config = test_config(state_path)
            config = Config(**{**config.__dict__, "telegram_mirror_chat_ids": ("-100private",)})
            state = StateStore(state_path)
            telegram = FakeTelegramClient()
            poller = Poller(config, FakeGitHubClient([]), FakeGenerator(), telegram, state)

            result = poller.source_draft(
                url="https://t.me/example/1",
                text="A useful community note about Codex.",
                dry_run=False,
                send_private=True,
            )

            self.assertEqual(result.status, "source_draft_sent")
            draft = state.get_draft(result.draft_id)
            self.assertEqual(draft.kind, "source")
            self.assertEqual(draft.source_url, "https://t.me/example/1")
            self.assertEqual(telegram.sent, [])

    def test_source_rich_send_private_uses_rich_message_sender(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            config = test_config(state_path)
            config = Config(**{**config.__dict__, "telegram_mirror_chat_ids": ("-100private",)})
            state = StateStore(state_path)
            telegram = FakeTelegramClient()
            poller = Poller(config, FakeGitHubClient([]), FakeGenerator(), telegram, state)

            result = poller.source_draft(
                url="https://t.me/example/1",
                text="A useful community note about Codex.",
                dry_run=False,
                send_private=True,
                rich=True,
            )

            self.assertEqual(result.status, "source_draft_sent")
            self.assertIn("<h2>", result.text)
            self.assertIn("https://t.me/example/1", result.text)
            self.assertEqual(state.get_draft(result.draft_id).kind, "source")
            self.assertEqual(telegram.sent_to_chat_ids, [])
            self.assertEqual(telegram.rich_sent_to_chat_ids[0][1], ("-100private",))

    def test_check_private_draft_mode_drafts_unseen_release_without_public_posting(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.6", "alpha", "## New Features\nAdded default tools approval mode.", "https://example.test/r", "2026-06-18T01:00:00Z", False, False, ())
            state = StateStore(state_path)
            state.mark_initialized()
            config = test_config(state_path)
            config = Config(
                **{
                    **config.__dict__,
                    "telegram_mirror_chat_ids": ("-100private",),
                    "auto_publish_mode": "private_draft",
                }
            )
            telegram = FakeTelegramClient()
            poller = Poller(config, FakeGitHubClient([release]), FakeGenerator(), telegram, state)

            result = poller.check(dry_run=False)

            self.assertEqual(result.posted_count, 0)
            self.assertEqual(result.drafted_count, 1)
            self.assertEqual(result.drafted_tags, ("rust-v0.141.0-alpha.6",))
            self.assertTrue(state.is_seen("101"))
            self.assertEqual(state.list_drafts()[0].tag_name, "rust-v0.141.0-alpha.6")
            self.assertEqual(state.recent_events()[0].event_type, "auto_draft_sent")
            self.assertEqual(telegram.sent, [])
            self.assertEqual(telegram.sent_to_chat_ids[0][1], ("-100private",))

    def test_check_private_draft_delivery_failure_does_not_mark_release_seen(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state_path = Path(temporary_directory) / "state.sqlite3"
            release = Release("101", "rust-v0.141.0-alpha.6", "alpha", "## New Features\nAdded default tools approval mode.", "https://example.test/r", "2026-06-18T01:00:00Z", False, False, ())
            state = StateStore(state_path)
            state.mark_initialized()
            config = test_config(state_path)
            config = Config(
                **{
                    **config.__dict__,
                    "telegram_mirror_chat_ids": ("-100private",),
                    "auto_publish_mode": "private_draft",
                }
            )
            telegram = FakeTelegramClient(fail_private=True)
            poller = Poller(config, FakeGitHubClient([release]), FakeGenerator(), telegram, state)

            output = StringIO()
            with redirect_stdout(output):
                result = poller.check(dry_run=False)

            self.assertEqual(result.posted_count, 0)
            self.assertEqual(result.drafted_count, 0)
            self.assertEqual(result.delivery_failed_count, 1)
            self.assertFalse(state.is_seen("101"))
            self.assertEqual(state.list_drafts()[0].status, "failed")
            self.assertEqual(state.recent_events()[0].event_type, "draft_failed")
            self.assertIn("delivery_failed", output.getvalue())


if __name__ == "__main__":
    unittest.main()
