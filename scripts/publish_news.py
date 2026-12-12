#!/usr/bin/env python3
"""Publish recent, geographically located triage results to news.json."""
from __future__ import annotations

import json
import math
import os
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urlparse


ROOT = Path(__file__).resolve().parents[1]
TRIAGE = ROOT / "candidates" / "gemini_triage_latest.json"
NEWS = ROOT / "news.json"
LIVE_WINDOW_HOURS = int(os.getenv("NEWS_LIVE_WINDOW_HOURS", "48"))
MAX_LIVE_ARTICLES = int(os.getenv("NEWS_MAX_LIVE_ARTICLES", "120"))
MOROCCO_BOUNDS = (20.5, 36.2, -17.5, -0.8)
MAX_LOCALITY_DISTANCE_KM = 50

def normalize_place(value):
    value = unicodedata.normalize("NFKD", str(value or "").casefold())
    value = "".join(char for char in value if not unicodedata.combining(char))
    value = value.translate(str.maketrans({
        "أ": "ا", "إ": "ا", "آ": "ا", "ة": "ه", "ى": "ي",
    }))
    return " ".join("".join(char if char.isalnum() else " " for char in value).split())

LOCALITY_COORDINATES = {
    "agadir": (30.42018, -9.59815), "casablanca": (33.57311, -7.58984),
    "rabat": (34.02088, -6.84165), "tanger": (35.76727, -5.79975),
    "tétouan": (35.57109, -5.37242), "tetouan": (35.57109, -5.37242),
    "fes": (34.03313, -5.00028), "fès": (34.03313, -5.00028),
    "meknes": (33.89352, -5.54727), "meknès": (33.89352, -5.54727),
    "marrakech": (31.62947, -7.98108), "marrakesh": (31.62947, -7.98108),
    "oujda": (34.68137, -1.90858), "nador": (35.16813, -2.93352),
    "berkane": (34.9185, -2.3229), "kenitra": (34.26101, -6.5802),
    "kénitra": (34.26101, -6.5802), "el jadida": (33.23164, -8.50071),
    "safi": (32.29939, -9.23718), "essaouira": (31.5125, -9.7697),
    "taroudant": (30.47028, -8.87695), "tiznit": (29.69742, -9.73162),
    "beni mellal": (32.33725, -6.34983), "béni mellal": (32.33725, -6.34983),
    "khouribga": (32.886023, -6.90628), "khénifra": (32.93405, -5.66861),
    "errachidia": (31.93115, -4.42625), "ouarzazate": (30.91894, -6.89341),
    "zagora": (30.33025, -5.83856), "midelt": (32.6852, -4.74512),
    "tinghir": (31.5156, -5.5332), "guelmim": (28.987, -10.05738),
    "tan-tan": (28.438, -11.103), "laayoune": (27.15337, -13.20333),
    "laâyoune": (27.15337, -13.20333), "dakhla": (23.68477, -15.95798),
    "settat": (33.001, -7.618), "azrou": (33.434, -5.224),
    "taza": (34.2133, -4.0103),
    "oued zem": (32.8627, -6.57359), "khémisset": (33.8172, -6.0663),
    "temara": (33.9278, -6.906), "témara": (33.9278, -6.906),
    "sidi ifni": (29.3792, -10.173),
}
NORMALIZED_LOCALITY_COORDINATES = {
    normalize_place(name): coordinates
    for name, coordinates in LOCALITY_COORDINATES.items()
}


def inside_morocco(lat, lng):
    south, north, west, east = MOROCCO_BOUNDS
    return south <= lat <= north and west <= lng <= east


def distance_km(first, second):
    lat1, lng1 = map(math.radians, first)
    lat2, lng2 = map(math.radians, second)
    delta_lat, delta_lng = lat2 - lat1, lng2 - lng1
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lng / 2) ** 2
    )
    return 6371 * 2 * math.asin(math.sqrt(haversine))


def candidate_matches_locality(candidate, locality):
    try:
        lat, lng = float(candidate["lat"]), float(candidate["lng"])
    except (KeyError, TypeError, ValueError):
        return False
    if not math.isfinite(lat) or not math.isfinite(lng) or not inside_morocco(lat, lng):
        return False

    country = normalize_place(candidate.get("country"))
    if country and country not in {"morocco", "maroc", "المغرب"}:
        return False

    normalized_locality = normalize_place(locality)
    locality_center = NORMALIZED_LOCALITY_COORDINATES.get(normalized_locality)
    if locality_center:
        return distance_km((lat, lng), locality_center) <= MAX_LOCALITY_DISTANCE_KM

    display_name = normalize_place(candidate.get("display_name"))
    if normalized_locality and display_name:
        return f" {normalized_locality} " in f" {display_name} "

    sources = candidate.get("supporting_sources", [])
    return isinstance(sources, (list, tuple, set)) and len(set(sources)) >= 2


def load_json(path: Path, fallback):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return fallback


def parse_timestamp(value):
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=timezone.utc)
        return parsed.astimezone(timezone.utc)
    except Exception:
        try:
            parsed = datetime.strptime(str(value), "%Y-%m-%d")
            return parsed.replace(tzinfo=timezone.utc)
        except Exception:
            return None


def is_recent_article(article, cutoff):
    published = parse_timestamp(article.get("published_at"))
    if published is None:
        published = parse_timestamp(article.get("date"))
    return published is None or published >= cutoff


def is_safe_url(value):
    try:
        parsed = urlparse(str(value or "").strip())
        return parsed.scheme in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def category_for(row):
    event_type = str(row.get("event_type") or "").lower()
    category = str(row.get("category") or "").lower()
    text = event_type + " " + category
    if any(word in text for word in ("sport", "football", "match", "match", "stadium", "tournament")):
        return "Sports"
    if any(word in text for word in ("business", "economy", "economic", "tourism", "hotel", "transport", "industry", "infrastructure", "municipal")):
        return "Economy"
    if any(word in text for word in ("politics", "government", "election", "court", "minister", "municipal council", "parliament")):
        return "Politics"
    if any(word in text for word in ("technology", "tech", "digital", "cyber", "startup", "science")):
        return "Tech"
    return "Society"


def geolocation_for(row):
    geolocation = row.get("geolocation") if isinstance(row.get("geolocation"), dict) else {}
    candidates = geolocation.get("candidates", [])
    if isinstance(candidates, list):
        for candidate in candidates:
            if isinstance(candidate, dict) and candidate_matches_locality(
                candidate, row.get("locality")
            ):
                return float(candidate["lat"]), float(candidate["lng"])

    locality = str(row.get("locality") or "").strip()
    locality_center = NORMALIZED_LOCALITY_COORDINATES.get(normalize_place(locality))
    if locality_center:
        return locality_center

    return None


def make_article(row, coords):
    locality = str(row.get("locality") or "").strip()
    venue = str(row.get("venue") or "").strip()
    if venue:
        city = venue + (", " + locality if locality and venue.lower() != locality.lower() else "")
    else:
        city = locality or "Morocco"

    published = parse_timestamp(row.get("published_at"))
    event_date = row.get("event_date") if parse_timestamp(row.get("event_date")) else None
    date = published.date().isoformat() if published else (
        event_date or datetime.now(timezone.utc).date().isoformat()
    )
    source_title = str(row.get("source_title") or row.get("publisher") or "News story")
    summary = str(row.get("event_summary") or source_title).strip()
    url = row.get("publisher_url")
    if not is_safe_url(url):
        url = None
    return {
        "id": "auto-" + str(row.get("candidate_id") or ""),
        "title": source_title,
        "summary": summary,
        "category": category_for(row),
        "city": city,
        "lat": coords[0],
        "lng": coords[1],
        "date": date,
        "published_at": published.isoformat().replace("+00:00", "Z") if published else None,
        "source_name": str(row.get("publisher") or "Google News"),
        "url": url,
    }


def merge_articles(existing, generated):
    by_id = {
        str(article["id"]): article
        for article in existing
        if isinstance(article, dict)
        and article.get("id")
        and not str(article["id"]).startswith("auto-")
    }
    for article in generated:
        by_id[article["id"]] = article
    return list(by_id.values())


def main():
    triage = load_json(TRIAGE, {})
    news = load_json(NEWS, {"articles": []})
    if not isinstance(triage, dict) or not isinstance(triage.get("results"), list):
        raise SystemExit("gemini_triage_latest.json is missing or invalid")

    cutoff = datetime.now(timezone.utc) - timedelta(hours=LIVE_WINDOW_HOURS)
    candidates = []
    for row in triage["results"]:
        if not isinstance(row, dict) or row.get("triage") not in ("promising", "maybe"):
            continue
        try:
            confidence = float(row.get("confidence") or 0)
        except (TypeError, ValueError):
            confidence = 0
        if confidence < 0.5:
            continue
        published = parse_timestamp(row.get("published_at"))
        if published is not None and published < cutoff:
            continue
        if published is None:
            event_date = parse_timestamp(row.get("event_date"))
            if event_date is not None and event_date < cutoff:
                continue
        coords = geolocation_for(row)
        if coords is None:
            continue
        article = make_article(row, coords)
        if not article["url"]:
            continue
        candidates.append((published or datetime.min.replace(tzinfo=timezone.utc), article))

    candidates.sort(key=lambda item: item[0], reverse=True)
    existing = news.get("articles", []) if isinstance(news.get("articles"), list) else []
    live_articles = merge_articles(existing, [article for _, article in candidates])
    live_articles = [
        article for article in live_articles
        if isinstance(article, dict)
        and is_recent_article(article, cutoff)
    ]
    live_articles.sort(key=lambda article: str(article.get("date") or ""), reverse=True)
    live_articles = live_articles[:MAX_LIVE_ARTICLES]

    report = {
        "last_updated": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "articles": live_articles,
    }
    NEWS.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "live_window_hours": LIVE_WINDOW_HOURS,
        "geolocated_candidates_considered": len(candidates),
        "published_live_articles": len(live_articles),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
