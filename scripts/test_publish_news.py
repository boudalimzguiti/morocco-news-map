import json
import sys
import unittest
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, str(Path(__file__).resolve().parent))

import publish_news
import gemini_triage


class PublishNewsTests(unittest.TestCase):
    def test_geolocation_accepts_candidate_near_named_locality(self):
        row = {
            "locality": "Agadir",
            "geolocation": {"candidates": [{"lat": 30.3893786, "lng": -9.4840294}]},
            "search_regions": ["Souss-Massa"],
        }
        lat, lng = publish_news.geolocation_for(row)
        self.assertAlmostEqual(lat, 30.3893786)
        self.assertAlmostEqual(lng, -9.4840294)

    def test_geolocation_falls_back_to_locality(self):
        row = {"locality": "Essaouira", "geolocation": {"candidates": []}, "search_regions": []}
        lat, lng = publish_news.geolocation_for(row)
        self.assertAlmostEqual(lat, 31.5125)
        self.assertAlmostEqual(lng, -9.7697)

    def test_locality_overrides_unrelated_search_region(self):
        row = {
            "locality": "Taza",
            "geolocation": {"status": "geocoder_error", "candidates": []},
            "search_regions": ["Casablanca-Settat"],
        }
        lat, lng = publish_news.geolocation_for(row)
        self.assertAlmostEqual(lat, 34.2133)
        self.assertAlmostEqual(lng, -4.0103)

    def test_wrong_city_candidate_falls_back_to_named_locality(self):
        row = {
            "locality": "Taza",
            "geolocation": {
                "candidates": [{
                    "lat": 33.57311,
                    "lng": -7.589843,
                    "display_name": "Casablanca, Morocco",
                    "country": "Morocco",
                }]
            },
            "search_regions": ["Casablanca-Settat"],
        }
        lat, lng = publish_news.geolocation_for(row)
        self.assertAlmostEqual(lat, 34.2133)
        self.assertAlmostEqual(lng, -4.0103)

    def test_unknown_locality_requires_matching_geocoder_label(self):
        good = {
            "lat": 33.9, "lng": -6.3, "display_name": "Tiflet, Morocco",
            "country": "Morocco",
        }
        bad = {
            "lat": 33.57311, "lng": -7.589843,
            "display_name": "Casablanca, Morocco", "country": "Morocco",
        }
        self.assertTrue(publish_news.candidate_matches_locality(good, "Tiflet"))
        self.assertFalse(publish_news.candidate_matches_locality(bad, "Tiflet"))

    def test_candidate_outside_morocco_is_rejected(self):
        candidate = {
            "lat": 48.8566, "lng": 2.3522,
            "display_name": "Casablanca, France", "country": "France",
        }
        self.assertFalse(publish_news.candidate_matches_locality(candidate, "Casablanca"))

    def test_without_locality_candidate_needs_provider_consensus(self):
        candidate = {"lat": 33.57311, "lng": -7.589843}
        self.assertFalse(publish_news.candidate_matches_locality(candidate, None))
        candidate["supporting_sources"] = ["Photon", "Nominatim"]
        self.assertTrue(publish_news.candidate_matches_locality(candidate, None))

    def test_triage_does_not_receive_search_bucket_as_location_evidence(self):
        prepared = gemini_triage.prepare({
            "title": "A story from Taza",
            "search_regions": ["Casablanca-Settat"],
        })
        self.assertNotIn("search_regions", prepared)

    def test_merge_drops_stale_automated_pins_but_keeps_verified_entries(self):
        merged = publish_news.merge_articles(
            [
                {"id": "auto-stale", "title": "Old incorrect pin"},
                {"id": "verified-story", "title": "Verified story"},
            ],
            [{"id": "auto-current", "title": "Current validated pin"}],
        )
        self.assertEqual(
            {article["id"] for article in merged},
            {"verified-story", "auto-current"},
        )

    def test_search_region_alone_never_sets_coordinates(self):
        row = {
            "locality": "Unmapped place",
            "geolocation": {"candidates": []},
            "search_regions": ["Casablanca-Settat"],
        }
        self.assertIsNone(publish_news.geolocation_for(row))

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
        self.assertEqual(article["published_at"], "2026-12-11T08:00:00Z")

    def test_live_window_uses_publication_timestamp_before_calendar_date(self):
        cutoff = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
        recent = {
            "date": "2026-12-10",
            "published_at": "2026-12-10T19:00:00Z",
        }
        stale = {
            "date": "2026-12-10",
            "published_at": "2026-12-10T07:59:00Z",
        }
        self.assertTrue(publish_news.is_recent_article(recent, cutoff))
        self.assertFalse(publish_news.is_recent_article(stale, cutoff))

    def test_live_window_falls_back_to_date_when_publication_time_is_missing(self):
        cutoff = datetime(2026, 12, 10, 8, 0, tzinfo=timezone.utc)
        self.assertFalse(
            publish_news.is_recent_article({"date": "2026-12-10"}, cutoff)
        )


if __name__ == "__main__":
    unittest.main()
