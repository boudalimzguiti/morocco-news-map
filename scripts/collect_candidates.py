#!/usr/bin/env python3
"""Collect multilingual Morocco news leads from Google News RSS.

This is discovery only: it does not approve stories, infer locations, or publish
anything to news.json. The ChatGPT verifier must open and validate each lead.
Uses only Python's standard library.
"""
from __future__ import annotations

import json
import asyncio
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed
from html.parser import HTMLParser

COLLECTOR_VERSION = "2026-12-08-gemini-expanded-v3"
MAX_ENRICH = 800
ENRICH_WORKERS = 10
ARTICLE_TEXT_LIMIT = 12000

class ArticlePageParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.meta = {}
        self.canonical = None
        self.title_parts = []
        self.paragraphs = []
        self.jsonld = []
        self._in_title = False
        self._in_p = False
        self._in_jsonld = False
        self._skip_depth = 0
        self._current = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "meta":
            key = (attrs.get("property") or attrs.get("name") or "").lower()
            if key and attrs.get("content"):
                self.meta[key] = attrs["content"].strip()
        elif tag == "link" and "canonical" in (attrs.get("rel") or "").lower():
            self.canonical = attrs.get("href")
        elif tag == "title":
            self._in_title = True
        elif tag == "script" and "ld+json" in (attrs.get("type") or "").lower():
            self._in_jsonld = True
            self._current = []
        elif tag in ("nav", "footer", "header", "aside", "style", "noscript"):
            self._skip_depth += 1
        elif tag == "p" and self._skip_depth == 0:
            self._in_p = True
            self._current = []

    def handle_endtag(self, tag):
        if tag == "title":
            self._in_title = False
        elif tag == "script" and self._in_jsonld:
            raw = "".join(self._current).strip()
            if raw:
                try:
                    self.jsonld.append(json.loads(raw))
                except Exception:
                    pass
            self._in_jsonld = False
            self._current = []
        elif tag == "p" and self._in_p:
            value = " ".join("".join(self._current).split())
            if len(value) > 35:
                self.paragraphs.append(value)
            self._in_p = False
            self._current = []
        elif tag in ("nav", "footer", "header", "aside", "style", "noscript") and self._skip_depth:
            self._skip_depth -= 1

    def handle_data(self, data):
        if self._in_jsonld:
            self._current.append(data)
        elif self._in_title:
            self.title_parts.append(data)
        elif self._in_p and self._skip_depth == 0:
            self._current.append(data)

def walk_jsonld(value, out):
    if isinstance(value, dict):
        for key, item in value.items():
            if key in ("articleBody", "headline", "description", "datePublished", "dateModified", "author", "publisher"):
                if isinstance(item, (str, int, float)):
                    out.setdefault(key, item)
                elif isinstance(item, dict) and key in ("author", "publisher"):
                    out.setdefault(key, item.get("name"))
            walk_jsonld(item, out)
    elif isinstance(value, list):
        for item in value:
            walk_jsonld(item, out)


def resolve_google_news_batch(items):
    """Resolve Google News wrapper URLs to publisher article URLs in one batch."""
    google_items = [
        item for item in items
        if "news.google.com" in urllib.parse.urlsplit(item.get("url", "")).netloc.lower()
    ]
    for item in items:
        if item not in google_items:
            item["publisher_url"] = item.get("url")
            item["url_resolution_status"] = "already_direct"
    if not google_items:
        return 0, 0
    try:
        from googlenewsdecoder import gnews_decoder_async
        urls = [item["url"] for item in google_items]
        results = asyncio.run(gnews_decoder_async(
            urls, interval=0.25, timeout=20.0, concurrency=5
        ))
        resolved = failed = 0
        for item, result in zip(google_items, results):
            target = result.get("decoded_url") if result.get("success") else None
            host = urllib.parse.urlsplit(target or "").netloc.lower()
            if target and host and "google.com" not in host:
                item["publisher_url"] = target
                item["url_resolution_status"] = "resolved"
                resolved += 1
            else:
                item["publisher_url"] = None
                item["url_resolution_status"] = "failed"
                item["url_resolution_error"] = str(result.get("message") or "No publisher URL returned")[:240]
                failed += 1
        return resolved, failed
    except Exception as exc:
        for item in google_items:
            item["publisher_url"] = None
            item["url_resolution_status"] = "failed"
            item["url_resolution_error"] = str(exc)[:240]
        return 0, len(google_items)

def enrich_candidate(candidate):
    url = candidate.get("publisher_url") or candidate.get("url", "")
    if candidate.get("url_resolution_status") == "failed" and "news.google.com" in urllib.parse.urlsplit(url).netloc.lower():
        return {
            "page_fetch_status": "failed",
            "page_fetch_error": candidate.get("url_resolution_error") or "Google News URL could not be resolved to a publisher page",
            "publisher_url": None,
            "page_title": None,
            "page_description": None,
            "page_published_at": None,
            "article_text": None,
        }
    result = {
        "page_fetch_status": "failed",
        "page_fetch_error": None,
        "publisher_url": candidate.get("publisher_url"),
        "page_title": None,
        "page_description": None,
        "page_published_at": None,
        "article_text": None,
    }
    try:
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "text/html,application/xhtml+xml"})
        with urllib.request.urlopen(request, timeout=15) as response:
            final_url = response.geturl()
            content_type = response.headers.get("Content-Type", "")
            if "html" not in content_type.lower():
                raise ValueError("Resolved URL did not return HTML")
            raw = response.read(2_000_000)
        charset = "utf-8"
        match = re.search(br"charset=[\"']?([\w-]+)", raw[:4096], re.I)
        if match:
            try:
                charset = match.group(1).decode("ascii")
            except Exception:
                pass
        html = raw.decode(charset, errors="replace")
        parser = ArticlePageParser()
        parser.feed(html)
        structured = {}
        for block in parser.jsonld:
            walk_jsonld(block, structured)
        description = (parser.meta.get("og:description") or parser.meta.get("description") or structured.get("description") or "").strip()
        title = (parser.meta.get("og:title") or structured.get("headline") or " ".join(parser.title_parts)).strip()
        article_body = structured.get("articleBody")
        if isinstance(article_body, str):
            body = " ".join(article_body.split())
        else:
            body = " ".join(parser.paragraphs)
        result.update({
            "page_fetch_status": "ok",
            "publisher_url": parser.canonical or final_url,
            "page_title": title[:500] or None,
            "page_description": description[:2000] or None,
            "page_published_at": structured.get("datePublished") or parser.meta.get("article:published_time") or parser.meta.get("date"),
            "article_text": body[:ARTICLE_TEXT_LIMIT] or None,
        })
        if not result["article_text"] and not result["page_description"]:
            result["page_fetch_status"] = "partial"
            result["page_fetch_error"] = "Page opened, but no usable article text or description was extracted"
    except Exception as exc:
        result["page_fetch_error"] = str(exc)[:240]
    return result

def enrich_candidates(items):
    selected = items[:MAX_ENRICH]
    completed = 0
    successful = 0
    with ThreadPoolExecutor(max_workers=ENRICH_WORKERS) as pool:
        futures = {pool.submit(enrich_candidate, item): item for item in selected}
        for future in as_completed(futures):
            item = futures[future]
            try:
                details = future.result()
            except Exception as exc:
                details = {"page_fetch_status": "failed", "page_fetch_error": str(exc)[:240]}
            item.update(details)
            completed += 1
            if details.get("page_fetch_status") in ("ok", "partial"):
                successful += 1
    return completed, successful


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

# Additional focused searches improve discovery beyond broad place-name queries.
# Each phrase is ORed within its own bucket, while locality terms remain required.
TOPIC_BUCKETS = {
    "ar": [
        "جماعة OR مجلس جماعي OR تدشين OR مشروع OR خدمات",
        "حادثة OR حريق OR فيضان OR مهرجان OR مباراة OR بطولة",
    ],
    "fr": [
        "commune OR conseil communal OR inauguration OR projet OR services",
        "accident OR incendie OR inondation OR festival OR match OR championnat",
    ],
    "en": [
        "municipality OR municipal council OR inauguration OR project OR services",
        "accident OR fire OR flood OR festival OR match OR tournament",
    ],
    "es": [
        "municipio OR consejo municipal OR inauguración OR proyecto OR servicios",
        "accidente OR incendio OR inundación OR festival OR partido OR torneo",
    ],
}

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
                place_query = " OR ".join('"' + place + '"' for place in chunk)
                query_variants = [("general", place_query)]
                for topic_index, topic_terms in enumerate(TOPIC_BUCKETS.get(language, []), start=1):
                    query_variants.append((f"topic_{topic_index}", f"({place_query}) ({topic_terms})"))
                for query_type, query in query_variants:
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
                            evidence = {"search_region": region, "query_language": language, "query_type": query_type, "query": query}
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
                                old_item = found[key]
                                old_item.setdefault("discovered_in", [])
                                if evidence not in old_item["discovered_in"]:
                                    old_item["discovered_in"].append(evidence)
                    except Exception as exc:
                        feed_errors.append({"region": region, "language": language, "query_type": query_type, "query": query, "error": str(exc)[:240]})

    items = sorted(
        found.values(),
        key=lambda x: x.get("published_at") or "",
        reverse=True,
    )[:MAX_ITEMS]
    for candidate in items:
        evidence = candidate.get("discovered_in", [])
        candidate["search_regions"] = sorted({e["search_region"] for e in evidence})
        candidate["query_languages"] = sorted({e["query_language"] for e in evidence})
    # Fetch the original publisher pages in parallel so the verifier receives
    # article-level evidence, not just RSS headlines. This remains discovery
    # support: extracted text is not automatic editorial approval.
    resolved_count, resolver_failed_count = resolve_google_news_batch(items[:MAX_ENRICH])
    enriched_count, enriched_success_count = enrich_candidates(items)
    page_status_counts = Counter(item.get("page_fetch_status", "not_attempted") for item in items)
    article_text_count = sum(bool((item.get("article_text") or "").strip()) for item in items)
    description_count = sum(bool((item.get("page_description") or "").strip()) for item in items)
    region_candidate_counts = Counter(
        region for item in items for region in item.get("search_regions", [])
    )
    language_query_candidate_counts = Counter(
        language for item in items for language in item.get("query_languages", [])
    )
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "collector_version": COLLECTOR_VERSION,
        "enrichment_limit": MAX_ENRICH,
        "collected_at": now.isoformat().replace("+00:00", "Z"),
        "lookback_hours": MAX_AGE_HOURS,
        "collector": "Google News RSS; discovery leads only",
        "feed_count_attempted": feed_count,
        "feed_count_failed": len(feed_errors),
        "candidate_count": len(items),
        "url_resolution_succeeded": resolved_count,
        "url_resolution_failed": resolver_failed_count,
        "enrichment_attempted": enriched_count,
        "enrichment_pages_usable": enriched_success_count,
        "page_fetch_status_counts": dict(page_status_counts),
        "article_text_count": article_text_count,
        "page_description_count": description_count,
        "enrichment_workers": ENRICH_WORKERS,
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
        "url_resolution_succeeded": resolved_count,
        "url_resolution_failed": resolver_failed_count,
        "enrichment_attempted": enriched_count,
        "enrichment_pages_usable": enriched_success_count,
        "page_fetch_status_counts": dict(page_status_counts),
        "article_text_count": article_text_count,
        "page_description_count": description_count,
        "enrichment_limit": MAX_ENRICH,
        "collector_version": COLLECTOR_VERSION,
        "region_candidate_counts": payload["region_candidate_counts"],
        "language_query_candidate_counts": payload["language_query_candidate_counts"],
        "output": str(OUTPUT.relative_to(ROOT)),
    }, ensure_ascii=False))
    return 0 if feed_count and len(feed_errors) < feed_count else 1

if __name__ == "__main__":
    raise SystemExit(main())
