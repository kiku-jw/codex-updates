import tempfile
import unittest
from pathlib import Path

from codex_updates.github import Release
from codex_updates.health import build_health_report, render_health_report
from codex_updates.state import StateStore


class HealthTests(unittest.TestCase):
    def test_health_report_shows_latest_seen_and_unseen_count(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            state = StateStore(Path(temporary_directory) / "state.sqlite3")
            state.mark_initialized()
            old = Release("100", "old", "old", "", "https://example.test/old", "2026-06-16T01:00:00Z", False, False, ())
            latest = Release("101", "latest", "latest", "", "https://example.test/latest", "2026-06-16T02:00:00Z", False, False, ())
            state.mark_seen(old.identifier, old.tag_name)
            state.record_event(event_type="posted", tag_name=old.tag_name, destination="public+mirrors")

            report = build_health_report([old, latest], state)
            text = render_health_report(report)

            self.assertTrue(report.initialized)
            self.assertEqual(report.latest_tag, "latest")
            self.assertFalse(report.latest_seen)
            self.assertEqual(report.unseen_count, 1)
            self.assertIn("latest=latest", text)
            self.assertIn("posted old", text)


if __name__ == "__main__":
    unittest.main()
