# Morocco News Engine — Stage B prototype

## Safety boundary

This is a candidate-discovery prototype. It never edits `news.json`, `archive/index.json`, monthly archives, or `index.html`; it never commits stories, geocodes locations, or publishes. Its output is a dry-run report and a separate candidate list. Human verification and a later, separately approved publication stage are required.

## Current capabilities

- Reads a versioned directory of Morocco's 12 administrative regions and locality aliases in Arabic, French/Latin spellings and Spanish where aliases are known.
- Reads only explicitly configured public RSS/Atom feeds from `config/sources.json`.
- Parses RSS and Atom with Python's standard library; filters entries to the last 48 hours (with a 12-hour future tolerance); matches locality aliases in title/summary; canonicalizes URL fragments and deduplicates within a run.
- Records source, language, publication date, matching locality evidence and a review status. Coordinates are intentionally absent.
- Emits a timestamped JSON report under `reports/`; no source URLs are prefilled because unverified feed endpoints must not be invented.

## Coverage limitations

The initial source registry is empty. Therefore the first dry run will report zero configured sources and zero candidates. This is an honest baseline, not evidence of comprehensive coverage. RSS polling does not establish that every municipality or language was searched. A future source-research stage must add individually verified feeds and separately implement compliant public-page adapters, with each actual locality/language/source attempt logged. Do not mark a locality covered merely because a region feed was fetched.

## Run locally

```sh
python -m unittest discover -s tests -v
python -m engine.collector --dry-run
python -m engine.validate --live news.json --index archive/index.json --archive-dir archive
```

The validator checks the existing live JSON contract and archive index/monthly file consistency. It is read-only. Its tests use isolated fixtures and do not rewrite production data.

## Source registry format

Each entry must include `id`, `name`, `url`, `language` (`ar`, `fr`, `en`, or `es`) and `region_ids`. Add a feed only after verifying that it is public, relevant, reachable, and permitted for automated retrieval. Keep source attribution and terms-of-use notes with source research. Never bypass authentication, paywalls, robots restrictions or rate limits.

## Editorial and location gate

A candidate is not a published story. The prototype only marks a possible locality match based on a title/summary alias. This is not sufficient proof of the exact place for map placement. Human review must confirm the direct article, date, precise municipality, neutral English title, two-sentence English summary, category, editorial exclusions and defensible coordinates before any later publication process. Broad multi-city stories and ambiguous location claims must be rejected or held for review. Never fabricate coordinates.

## Workflow

`.github/workflows/news-engine-dry-run.yml` supports manual and daily runs, executes tests and discovery, and uploads the report. It has `contents: read` only. It cannot push commits or alter production data. GitHub Actions cron is UTC; local execution time may differ during Morocco's daylight-saving changes.
