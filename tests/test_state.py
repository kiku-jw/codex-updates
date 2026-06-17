import tempfile
import unittest
from pathlib import Path

from codex_updates.state import StateStore


class StateStoreTests(unittest.TestCase):
    def test_seen_releases_are_persisted(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            db_path = Path(temporary_directory) / "state.sqlite3"
            store = StateStore(db_path)
            store.mark_seen("101", "rust-v0.141.0-alpha.3")

            reopened = StateStore(db_path)

            self.assertTrue(reopened.is_seen("101"))
            self.assertFalse(reopened.is_seen("102"))

    def test_initialization_flag_is_persisted(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            db_path = Path(temporary_directory) / "state.sqlite3"
            store = StateStore(db_path)

            self.assertFalse(store.is_initialized())

            store.mark_initialized()
            reopened = StateStore(db_path)

            self.assertTrue(reopened.is_initialized())

    def test_drafts_and_events_are_persisted(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            db_path = Path(temporary_directory) / "state.sqlite3"
            store = StateStore(db_path)

            draft_id = store.create_draft(
                kind="release",
                text="<b>Draft</b>",
                release_identifier="101",
                tag_name="rust-v0.141.0-alpha.3",
                title="Useful update",
                source_url="https://example.test/release",
            )
            event_id = store.record_event(
                event_type="draft_sent",
                release_identifier="101",
                tag_name="rust-v0.141.0-alpha.3",
                destination="private",
                detail=f"draft_id={draft_id}",
            )

            reopened = StateStore(db_path)
            draft = reopened.get_draft(draft_id)
            events = reopened.recent_events()

            self.assertIsNotNone(draft)
            self.assertEqual(draft.identifier, draft_id)
            self.assertEqual(draft.status, "pending")
            self.assertEqual(draft.tag_name, "rust-v0.141.0-alpha.3")
            self.assertEqual(events[0].identifier, event_id)
            self.assertEqual(events[0].event_type, "draft_sent")

            reopened.mark_draft_published(draft_id)

            self.assertEqual(reopened.get_draft(draft_id).status, "published")

            reopened.mark_draft_failed(draft_id)

            self.assertEqual(reopened.get_draft(draft_id).status, "failed")


if __name__ == "__main__":
    unittest.main()
