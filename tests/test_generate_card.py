import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

import generate_card as card


class StatsTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 10, 7, 15, 0, tzinfo=timezone.utc)
        first = self.now.date() - timedelta(days=364)
        self.days = [
            {
                "date": (first + timedelta(days=i)).isoformat(),
                "contributionCount": 1 if i in (0, 1, 2, 200, 201) else 0,
            }
            for i in range(365)
        ]
        self.payload = {
            "data": {
                "user": {
                    "contributionsCollection": {
                        "contributionCalendar": {
                            "weeks": [{"contributionDays": self.days}]
                        }
                    }
                }
            }
        }

    def fetch(self, payload=None):
        with patch.object(
            card,
            "_graphql",
            return_value=self.payload if payload is None else payload,
        ) as graphql:
            result = card.fetch_live_stats("example", "unused", now=self.now)
            return result, graphql.call_args.args[1]

    def test_explicit_window_and_streak(self):
        result, variables = self.fetch()
        self.assertEqual(variables["from"], "2025-10-08T00:00:00Z")
        self.assertEqual(variables["to"], "2026-10-07T15:00:00Z")
        self.assertEqual(result["LONGEST_STREAK"], 3)

    def test_days_outside_window_do_not_extend_streak(self):
        first = self.now.date() - timedelta(days=365)
        self.days.insert(0, {"date": first.isoformat(), "contributionCount": 1})
        self.days.reverse()
        self.assertEqual(self.fetch()[0]["LONGEST_STREAK"], 3)

    def test_zero_activity(self):
        for day in self.days:
            day["contributionCount"] = 0
        result, _ = self.fetch()
        self.assertEqual(result["LONGEST_STREAK"], 0)

    def test_graphql_error_is_not_zero_activity(self):
        with self.assertRaises(ValueError):
            self.fetch(payload={"errors": [{"message": "Unavailable"}]})
        with self.assertRaises(ValueError):
            self.fetch(payload={"data": {"user": None}})

    def test_incomplete_calendar_is_rejected(self):
        self.days.pop(4)
        with self.assertRaises(ValueError):
            self.fetch()

    def test_render_streak_svg_matches_dark_flat_style(self):
        svg = card.render_streak_svg(18)
        self.assertIn('height="32"', svg)
        self.assertIn('rx="0"', svg)
        self.assertIn('fill="#111318"', svg)
        self.assertIn("longest streak", svg)
        self.assertIn(">18d<", svg)
        with self.assertRaises(ValueError):
            card.render_streak_svg(-1)

    def test_update_preserves_surrounding_readme_and_is_idempotent(self):
        before = '<p>\n  <a href="https://gemini.google.com/"><img src="./assets/badges/gemini.svg" alt="I ♥ Google Gemini" height="32"></a>\n'
        after = "\n</p>\n"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "README.md"
            badge_path = Path(directory) / "assets" / "badges" / "streak.svg"
            path.write_text(before + card.START_MARKER + "\nold\n" + card.END_MARKER + after, encoding="utf-8")
            card.write_streak_badge(badge_path, card.sample_stats())
            card.update_readme(path, card.sample_stats())
            updated = path.read_text(encoding="utf-8")
            self.assertEqual(updated, before + card.build_badges_line(card.sample_stats()) + after)
            self.assertIn("./assets/badges/streak.svg", updated)
            self.assertNotIn("img.shields.io", updated)
            self.assertTrue(badge_path.exists())
            self.assertIn(">18d<", badge_path.read_text(encoding="utf-8"))
            card.update_readme(path, card.sample_stats())
            self.assertEqual(path.read_text(encoding="utf-8"), updated)

    def test_invalid_markers_leave_readme_untouched(self):
        samples = [
            "no markers",
            card.END_MARKER + card.START_MARKER,
            card.START_MARKER * 2 + card.END_MARKER,
        ]
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "README.md"
            for source in samples:
                path.write_text(source, encoding="utf-8")
                with self.assertRaises(ValueError):
                    card.update_readme(path, card.sample_stats())
                self.assertEqual(path.read_text(encoding="utf-8"), source)


if __name__ == "__main__":
    unittest.main()
