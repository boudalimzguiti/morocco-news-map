#!/usr/bin/env python3
"""Collect multilingual Morocco news leads from Google News RSS.

This is discovery only: it does not approve stories, infer locations, or publish
anything to news.json. The ChatGPT verifier must open and validate each lead.
Uses only Python's standard library.
"""
from __future__ import annotations

import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "candidates" / "latest.json"
MAX_AGE_HOURS = 72
MAX_ITEMS = 800
REQUEST_TIMEOUT = 20
USER_AGENT = "MoroccoNewsMapCandidateCollector/1.0 (+https://github.com/boudalimzguiti/morocco-news-map)"

# Region-specific place names are intentionally broad. The feed is a lead
# generator; exact locality, date, source and coordinates are verified later.
REGIONS = [
    ("Tanger-Tétouan-Al Hoceïma", ["Tangier", "Tanger", "Tetouan", "Tétouan", "Martil", "Mdiq", "Fnideq", "Chefchaouen", "Al Hoceima", "Larache", "Ouezzane", "Ksar El Kebir", "طنجة", "تطوان", "المضيق", "الفنيدق", "شفشاون", "الحسيمة", "العرائش"]),
    ("Oriental", ["Oujda", "Nador", "Berkane", "Driouch", "Taourirt", "Jerada", "Guercif", "Figuig", "وجدة", "الناظور", "بركان", "الدريوش", "تاوريرت", "جرادة", "جرسيف", "فجيج"]),
    ("Fès-Meknès", ["Fes", "Fès", "Meknes", "Meknès", "Taza", "Sefrou", "Ifrane", "Azrou", "El Hajeb", "Taounate", "فاس", "مكناس", "تازة", "صفرو", "إفران", "تاونات"]),
    ("Rabat-Salé-Kénitra", ["Rabat", "Sale", "Salé", "Temara", "Témara", "Skhirat", "Kenitra", "Kénitra", "Sidi Kacem", "Sidi Slimane", "Khemisset", "Khémisset", "الرباط", "سلا", "تمارة", "القنيطرة", "سيدي قاسم", "الخميسات"]),
    ("Casablanca-Settat", ["Casablanca", "Mohammedia", "Benslimane", "Bouznika", "El Jadida", "Azemmour", "Settat", "Berrechid", "Bouskoura", "Nouaceur", "Sidi Bennour", "الدار البيضاء", "المحمدية", "بنسليمان", "الجديدة", "سطات", "برشيد"]),
    ("Marrakech-Safi", ["Marrakech", "Marrakesh", "Safi", "Essaouira", "Chichaoua", "Youssoufia", "El Kelaa des Sraghna", "Rhamna", "Imintanoute", "مراكش", "آسفي", "الصويرة", "شيشاوة", "اليوسفية", "قلعة السراغنة"]),
    ("Drâa-Tafilalet", ["Errachidia", "Ouarzazate", "Midelt", "Tinghir", "Zagora", "Erfoud", "Rissani", "Goulmima", "Tinejdad", "الرشيدية", "ورزازات", "ميدلت", "تنغير", "زاكورة", "أرفود"]),
    ("Souss-Massa", ["Agadir", "Inezgane", "Ait Melloul", "Aït Melloul", "Taroudant", "Tiznit", "Tata", "Biougra", "أكادير", "إنزكان", "آيت ملول", "تارودانت", "تزنيت", "طاطا"]),
    ("Guelmim-Oued Noun", ["Guelmim", "Tan-Tan", "Tantan", "Sidi Ifni", "Assa", "Zag", "كلميم", "طانطان", "سيدي إفني", "أسا"]),
    ("Laâyoune-Sakia El Hamra", ["Laayoune", "Laâyoune", "Boujdour", "Tarfaya", "Es-Semara", "العيون", "بوجدور", "طرفاية", "السمارة"]),
    ("Dakhla-Oued Ed-Dahab", ["Dakhla", "Aousserd", "الداخلة", "أوسرد"]),
    ("Beni Mellal-Khénifra", ["Beni Mellal", "Béni Mellal", "Khouribga", "Fquih Ben Salah", "Khénifra", "Khenifra", "Azilal", "Kasba Tadla", "Oued Zem", "Bejaad", "Demnate", "بني ملال", "خريبكة", "الفقيه بن صالح", "خنيفرة", "أزيلال", "قصبة تادلة", "واد زم"]),
]

LANGUAGES = [
    ("ar", "ar", "أخبار", "المغرب"),
    ("fr", "fr", "actualités", "Maroc"),
    ("en", "en", "news", "Morocco"),
    ("es", "es", "noticias", "Marruecos"),
]

def google_news_url(query: str, language: str) -> str:
    hl, ceid_lang, keyword, country_name = next(x for x in LANGUAGES if x[0] == language)
    params = {
        "q": f'({query}) {country_name} {keyword}',
        "hl": hl,
        "gl": "MA",
        "ceid": f"MA:{ceid_lang}",
    }
    return "https://news.google.com/rss/search?" + urllib.parse.urlencode(params)

def parse_date(value: str | None) -> str | None:
    if not value:
        return None
    try:
        dt = parsedate_to_datetime(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")
    except (TypeError, ValueError, OverflowError):
        return None

def canonical_url(url: str) -> str:
    try:
        p = urllib.parse.urlsplit(url.strip())
        host = p.netloc.lower().removeprefix("www.")
        path = re.sub(r"/+$", "", p.path)
        if host.endswith("news.google.com"):
            return url.strip().split("&", 1)[0]
        return urllib.parse.urlunsplit((p.scheme.lower(), host, path, "", ""))
    except Exception:
        return url.strip()

def fetch_feed(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    last_error = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
                return response.read()
        except Exception as exc:
            last_error = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    raise last_error

def main() -> int:
    now = datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=MAX_AGE_HOURS)
    found: dict[str, dict] = {}
    feed_errors = []
    feed_count = 0

    for region, places in REGIONS:
        # Google News supports OR terms; split to avoid excessively long URLs.
        chunks = [places[i:i + 7] for i in range(0, len(places), 7)]
        for language, _, _, _ in LANGUAGES:
            for chunk in chunks:
                query = " OR ".join('"' + place + '"' for place in chunk)
                url = google_news_url(query, language)
                feed_count += 1
                try:
                    root = ET.fromstring(fetch_feed(url))
                    for item in root.findall("./channel/item"):
                        title = (item.findtext("title") or "").strip()
                        link = (item.findtext("link") or "").strip()
                        if not title or not link:
                            continue
                        published = parse_date(item.findtext("pubDate"))
                        if published:
                            published_dt = datetime.fromisoformat(published.replace("Z", "+00:00"))
                            if published_dt < cutoff or published_dt > now + timedelta(hours=6):
                                continue
                        source_node = item.find("source")
                        source = (source_node.text or "").strip() if source_node is not None else ""
                        if source.lower().startswith(("http://", "https://")):
                            source = ""
                        key = canonical_url(link)
                        evidence = {"search_region": region, "query_language": language, "query": query}
                        if key not in found:
                            found[key] = {
                                "title": title,
                                "url": link,
                                "feed_source_hint": source or None,
                                "published_at": published,
                                "discovered_at": now.isoformat().replace("+00:00", "Z"),
                                "discovered_in": [evidence],
                            }
                        else:
                            # Preserve every search bucket that surfaced this lead.
                            old = found[key]
                            old.setdefault("discovered_in", [])
                            if evidence not in old["discovered_in"]:
                                old["discovered_in"].append(evidence)
                except Exception as exc:
                    feed_errors.append({"region": region, "language": language, "query": query, "error": str(exc)[:240]})

    items = sorted(
        found.values(),
        key=lambda x: x.get("published_at") or "",
        reverse=True,
    )[:MAX_ITEMS]
    for candidate in items:
        evidence = candidate.get("discovered_in", [])
        candidate["search_regions"] = sorted({e["search_region"] for e in evidence})
        candidate["query_languages"] = sorted({e["query_language"] for e in evidence})
    region_candidate_counts = Counter(
        region for item in items for region in item.get("search_regions", [])
    )
    language_query_candidate_counts = Counter(
        language for item in items for language in item.get("query_languages", [])
    )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "collected_at": now.isoformat().replace("+00:00", "Z"),
        "lookback_hours": MAX_AGE_HOURS,
        "collector": "Google News RSS; discovery leads only",
        "feed_count_attempted": feed_count,
        "feed_count_failed": len(feed_errors),
        "candidate_count": len(items),
        "region_candidate_counts": dict(region_candidate_counts),
        "language_query_candidate_counts": dict(language_query_candidate_counts),
        "feed_errors": feed_errors[:50],
        "candidates": items,
    }
    OUTPUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "feed_count_attempted": feed_count,
        "feed_count_failed": len(feed_errors),
        "candidate_count": len(items),
        "region_candidate_counts": payload["region_candidate_counts"],
        "language_query_candidate_counts": payload["language_query_candidate_counts"],
        "output": str(OUTPUT.relative_to(ROOT)),
    }, ensure_ascii=False))
    return 0 if feed_count and len(feed_errors) < feed_count else 1

if __name__ == "__main__":
    raise SystemExit(main())
