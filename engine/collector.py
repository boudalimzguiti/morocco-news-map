"""Conservative RSS/Atom candidate discovery; no publishing or geocoding."""
from __future__ import annotations
import argparse, datetime as dt, hashlib, json, re, unicodedata, urllib.error, urllib.request, xml.etree.ElementTree as ET
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
LANGUAGES = ("ar", "fr", "en", "es")

def norm(value: str) -> str:
    value = unicodedata.normalize("NFKD", value.casefold())
    value = "".join(c for c in value if not unicodedata.combining(c))
    return re.sub(r"[^\w]+", " ", value).strip()

def load_json(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))

def parse_date(raw: str | None):
    if not raw: return None
    try:
        value = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
        if value.tzinfo is None: value = value.replace(tzinfo=dt.timezone.utc)
        return value.astimezone(dt.timezone.utc)
    except ValueError:
        pass
    from email.utils import parsedate_to_datetime
    try:
        value = parsedate_to_datetime(raw)
        return (value if value.tzinfo else value.replace(tzinfo=dt.timezone.utc)).astimezone(dt.timezone.utc)
    except (TypeError, ValueError, OverflowError):
        return None

def text_of(node, names):
    for name in names:
        found = node.find(name)
        if found is not None and found.text: return found.text.strip()
    return ""

def entry_link(node):
    for link in node.findall("link") + node.findall("{*}link"):
        href = link.attrib.get("href")
        if href: return href
        if link.text and link.text.strip(): return link.text.strip()
    return ""

def match_localities(text: str, regions: dict):
    hay = f" {norm(text)} "
    found = []
    for region in regions["regions"]:
        for locality in region["localities"]:
            names = [locality["name"], *locality.get("aliases", [])]
            if any(f" {norm(name)} " in hay for name in names if norm(name)):
                found.append({"region_id": region["id"], "region": region["name"], "locality": locality["name"]})
    return found

def fetch_feed(source, timeout=20):
    request = urllib.request.Request(source["url"], headers={"User-Agent":"MoroccoNewsMapResearch/0.2 (+public RSS reader)"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        if response.status != 200: raise RuntimeError(f"HTTP {response.status}")
        payload = response.read(3_000_001)
    if len(payload) > 3_000_000: raise RuntimeError("Feed exceeds 3 MB safety limit")
    root = ET.fromstring(payload)
    nodes = root.findall(".//item") or root.findall(".//{*}entry")
    out = []
    for node in nodes:
        title = text_of(node, ["title", "{*}title"])
        summary = text_of(node, ["description", "summary", "{*}summary", "{*}content"])
        link = entry_link(node)
        date_raw = text_of(node, ["pubDate", "published", "updated", "{*}published", "{*}updated"])
        if title and link: out.append({"title":title, "summary":summary, "url":link, "date_raw":date_raw})
    return out

def run(dry_run=True, now=None):
    now = now or dt.datetime.now(dt.timezone.utc)
    regions = load_json(ROOT / "config/regions.json")
    registry = load_json(ROOT / "config/sources.json")
    candidates, coverage = [], []
    seen = set()
    known_region_ids = {r["id"] for r in regions["regions"]}
    for source in registry["sources"]:
        required = {"id", "name", "url", "language", "region_ids", "scope"}
        region_ids = source.get("region_ids", []) if isinstance(source, dict) else []
        if (not required.issubset(source) or source["language"] not in LANGUAGES
                or not isinstance(region_ids, list) or not region_ids
                or not set(region_ids).issubset(known_region_ids) or source["scope"] not in {"national", "multi_region", "regional"}):
            coverage.append({"source_id":source.get("id","unknown"),"coverage_level":"invalid_source_config","method":"rss_feed","language":source.get("language"),"success":False,"locality_search_completed":False,"error":"Invalid source configuration or unknown/empty region_ids","checked_at":now.isoformat()})
            continue
        selected_regions = [r for r in regions["regions"] if r["id"] in region_ids]
        try:
            entries = fetch_feed(source)
            region_hits = {r["id"]:set() for r in selected_regions}
            region_candidate_counts = {r["id"]:0 for r in selected_regions}
            for item in entries:
                published = parse_date(item["date_raw"])
                if not published or published > now + dt.timedelta(hours=12) or published < now - dt.timedelta(hours=48): continue
                evidence = match_localities(item["title"] + " " + item["summary"], {"regions": selected_regions})
                if not evidence: continue
                canonical = item["url"].split("#",1)[0].rstrip("/")
                key = hashlib.sha256(canonical.encode()).hexdigest()
                if key in seen: continue
                seen.add(key)
                candidates.append({"candidate_id":key[:20],"title_original":item["title"],"summary_original":item["summary"],"url":canonical,"published_at":published.isoformat(),"source_id":source["id"],"source_name":source["name"],"language":source["language"],"location_matches":evidence,"location_evidence":"Matched locality alias in feed title/summary; coordinates not inferred","status":"needs_review","rejection_reasons":[]})
                for match in evidence:
                    region_hits[match["region_id"]].add(match["locality"])
                    region_candidate_counts[match["region_id"]] += 1
            if source["scope"] == "regional":
                for region in selected_regions:
                    coverage.append({"source_id":source["id"],"source_name":source["name"],"coverage_level":"regional_feed_poll","region_id":region["id"],"region":region["name"],"method":"rss_feed","language":source["language"],"success":True,"entries_seen":len(entries),"candidate_count":region_candidate_counts[region["id"]],"locality_hits":sorted(region_hits[region["id"]]),"locality_search_completed":False,"checked_at":now.isoformat()})
            else:
                coverage.append({"source_id":source["id"],"source_name":source["name"],"coverage_level":source["scope"]+"_feed_poll","scope_region_ids":region_ids,"method":"rss_feed","language":source["language"],"success":True,"entries_seen":len(entries),"candidate_count":sum(region_candidate_counts.values()),"locality_hits":sorted({name for values in region_hits.values() for name in values}),"locality_search_completed":False,"checked_at":now.isoformat()})
        except (urllib.error.URLError, TimeoutError, ET.ParseError, RuntimeError, OSError) as exc:
            if source["scope"] == "regional":
                for region in selected_regions:
                    coverage.append({"source_id":source["id"],"source_name":source["name"],"coverage_level":"regional_feed_poll","region_id":region["id"],"region":region["name"],"method":"rss_feed","language":source["language"],"success":False,"locality_search_completed":False,"error":str(exc)[:300],"checked_at":now.isoformat()})
            else:
                coverage.append({"source_id":source["id"],"source_name":source["name"],"coverage_level":source["scope"]+"_feed_poll","scope_region_ids":region_ids,"method":"rss_feed","language":source["language"],"success":False,"locality_search_completed":False,"error":str(exc)[:300],"checked_at":now.isoformat()})
    report = {"generated_at":now.isoformat(),"dry_run":dry_run,"sources_configured":len(registry["sources"]),"candidates_found":len(candidates),"feed_poll_records":len(coverage),"successful_feed_poll_records":sum(1 for row in coverage if row.get("success")),"municipality_searches_completed":0,"coverage":coverage,"coverage_note":"A successful regional RSS feed poll is not a municipality-level search. locality_hits records only municipalities explicitly named in matched feed entries; it does not claim those municipalities were independently searched."}
    outdir = ROOT / "reports"
    outdir.mkdir(exist_ok=True)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    (outdir / f"dry-run-{stamp}.json").write_text(json.dumps({"report":report,"candidates":candidates},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return report

if __name__ == "__main__":
    parser=argparse.ArgumentParser(); parser.add_argument("--dry-run",action="store_true",default=True)
    args=parser.parse_args(); run(dry_run=args.dry_run)
