# Morocco News Engine — Stage C source and coverage pilot

## Safety boundary
This remains a candidate-discovery prototype. It never edits `news.json`, `archive/index.json`, monthly archives, or `index.html`; it never commits stories, geocodes locations, or publishes. Human verification and a later, separately approved publication stage are required.

## Source pilot
The source registry contains five RSS/Atom endpoints:
- Hespress Arabic and Hespress English (national feeds)
- Le Matin's publisher-listed Régions feed (French)
- Kech24 (Marrakech-Safi)
- Baba Sabta's publisher-listed Northern News feed (Tanger-Tétouan-Al Hoceïma)

The registry records the evidence page and verification method for each endpoint. Directory/listing evidence is not the same as a successful fetch from this runner. Every dry run tests actual HTTP access, XML parsing, and feed entries. A source that fails is reported as failed; it is not silently treated as covered.

## Coverage semantics — important
The report distinguishes **regional feed polling** from **municipality-level search**:
- A successful regional feed poll records one source × region × language check. A national or multi-region feed is recorded once with its declared region scope.
- It does not claim that every municipality in that region was searched.
- `locality_hits` lists only municipality names explicitly matched in recent feed titles/summaries. These are observed story mentions, not completed municipality searches.
- `municipality_searches_completed` remains zero until a dedicated locality-specific search adapter is implemented and logged.

This prevents a national or regional feed from inflating the map's municipality coverage score.

## Current capabilities
- Reads a versioned directory of Morocco's 12 administrative regions and locality aliases.
- Reads only explicitly configured feed endpoints.
- Parses RSS and Atom with Python's standard library; filters entries to the last 48 hours (with a 12-hour future tolerance); matches locality aliases in title/summary; canonicalizes URL fragments and deduplicates within a run.
- Records source, language, publication date, locality-match evidence and review status. Coordinates are intentionally absent.
- Emits a timestamped JSON report under `reports/`; no live map or archive data is changed.

## Remaining limitations
- This is a five-feed pilot, not comprehensive national coverage. Arabic, French and English are represented; Spanish coverage is not yet configured.
- RSS feeds do not establish that every municipality or language was searched. Dedicated municipality-level discovery adapters and a broader verified source directory are still required.
- A title/summary alias match is not sufficient proof for map placement. Human review must confirm the direct article, date, precise municipality, neutral English title, two-sentence English summary, category, editorial exclusions and defensible coordinates before any later publication process.
- Broad multi-city stories and ambiguous location claims must be rejected or held for review. Never fabricate coordinates.

## Run locally
```sh
python -m unittest discover -s tests -v
python -m engine.collector --dry-run
python -m engine.validate --live news.json --index archive/index.json --archive-dir archive
```

The validator checks the existing live JSON contract and archive index/monthly file consistency. It is read-only. The workflow is read-only and does not publish or commit data.

## Source policy
Use only public feeds and permitted public pages. Never bypass authentication, paywalls, robots restrictions or rate limits. Keep evidence URLs and verification notes with each source. A feed is considered operational only after a real fetch succeeds in the scheduled runner.
