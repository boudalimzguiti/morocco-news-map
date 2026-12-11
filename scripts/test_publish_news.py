import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import publish_news


class PublishNewsTests(unittest.TestCase):
    def test_geolocation_prefers_verified_candidate(self):
        row = {
            "locality": "Agadir",
            "geolocation": {"candidates": [{"lat": 30.3893786, "lng": -9.4840294}]},
            "search_regions": ["Souss-Massa"],
        }
        lat, lng = publish_news.geolocation_for(row, {})
        self.assertAlmostEqual(lat, 30.3893786)
        self.assertAlmostEqual(lng, -9.4840294)

    def test_geolocation_falls_back_to_locality(self):
        row = {"locality": "Essaouira", "geolocation": {"candidates": []}, "search_regions": []}
        lat, lng = publish_news.geolocation_for(row, {})
        self.assertAlmostEqual(lat, 31.5125)
        self.assertAlmostEqual(lng, -9.7697)

    def test_make_article_is_safe_for_missing_optional_fields(self):
        row = {
            "candidate_id": "abc123",
            "source_title": "A local story",
            "event_summary": "A concrete local event.",
            "publisher": "Example News",
            "publisher_url": "https://example.com/story",
            "event_date": "2026-12-11",
            "published_at": "2026-12-11T08:00:00Z",
            "locality": "Rabat",
        }
        article = publish_news.make_article(row, (34.02088, -6.84165))
        self.assertEqual(article["id"], "auto-abc123")
        self.assertEqual(article["city"], "Rabat")
        self.assertEqual(article["lat"], 34.02088)
        self.assertEqual(article["category"], "Society")


if __name__ == "__main__":
    unittest.main()
