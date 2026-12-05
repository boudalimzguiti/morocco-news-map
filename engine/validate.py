"""Read-only validation for live map, archive JSON and discovery coverage contracts."""
from __future__ import annotations
import argparse, datetime as dt, json, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
ARTICLE_FIELDS={"id","title","summary","category","city","lat","lng","date","source_name","url"}
CATEGORIES={"Economy","Politics","Sports","Tech","Society"}

def validate_live(data):
    errors=[]
    if not isinstance(data,dict) or set(data)!={"last_updated","articles"}: return ["Live root must contain exactly last_updated and articles"]
    if not isinstance(data["articles"],list): return ["articles must be an array"]
    ids=set(); urls=set()
    for i,a in enumerate(data["articles"]):
        prefix=f"articles[{i}]"
        if not isinstance(a,dict) or set(a)!=ARTICLE_FIELDS: errors.append(f"{prefix}: incorrect article fields"); continue
        if not isinstance(a["id"],str) or not a["id"]: errors.append(f"{prefix}: invalid id")
        elif a["id"] in ids: errors.append(f"{prefix}: duplicate id")
        ids.add(a["id"])
        if a["category"] not in CATEGORIES: errors.append(f"{prefix}: invalid category")
        if not isinstance(a["lat"],(int,float)) or not -90<=a["lat"]<=90: errors.append(f"{prefix}: invalid latitude")
        if not isinstance(a["lng"],(int,float)) or not -180<=a["lng"]<=180: errors.append(f"{prefix}: invalid longitude")
        if not isinstance(a["url"],str) or not re.match(r"^https?://",a["url"]): errors.append(f"{prefix}: invalid URL")
        elif a["url"] in urls: errors.append(f"{prefix}: duplicate URL")
        urls.add(a["url"])
        try: dt.date.fromisoformat(a["date"][:10])
        except (TypeError,ValueError): errors.append(f"{prefix}: invalid date")
    return errors

def is_within_live_window(date_value, now, days=3):
    try:
        value=dt.datetime.fromisoformat(str(date_value).replace("Z", "+00:00"))
        if value.tzinfo is None: value=value.replace(tzinfo=dt.timezone.utc)
        current=now if now.tzinfo else now.replace(tzinfo=dt.timezone.utc)
        return current-dt.timedelta(days=days) <= value <= current+dt.timedelta(hours=12)
    except (TypeError,ValueError):
        return False

def validate_coverage(rows):
    errors=[]
    if not isinstance(rows,list): return ["Coverage must be an array"]
    for i,row in enumerate(rows):
        if not isinstance(row,dict): errors.append(f"coverage[{i}]: row must be an object"); continue
        for field in ("source_id","coverage_level","method","language","success","locality_search_completed"):
            if field not in row: errors.append(f"coverage[{i}]: missing {field}")
        if row.get("language") not in {"ar","fr","en","es"}: errors.append(f"coverage[{i}]: unsupported language")
        if row.get("coverage_level") not in {"national_feed_poll","multi_region_feed_poll","regional_feed_poll"}: errors.append(f"coverage[{i}]: unsupported coverage_level")
        if row.get("method") == "rss_feed" and row.get("locality_search_completed") is not False:
            errors.append(f"coverage[{i}]: regional RSS polling cannot claim municipality-level search")
        if row.get("success") is False and not row.get("error"): errors.append(f"coverage[{i}]: failed search needs an error")
        if row.get("success") is True and row.get("coverage_level") == "regional_feed_poll" and not row.get("region_id"): errors.append(f"coverage[{i}]: successful regional poll needs region_id")
        if row.get("success") is True and row.get("coverage_level") in {"national_feed_poll","multi_region_feed_poll"} and not row.get("scope_region_ids"): errors.append(f"coverage[{i}]: broad feed poll needs scope_region_ids")
        if row.get("locality_hits") is not None and not isinstance(row.get("locality_hits"),list): errors.append(f"coverage[{i}]: locality_hits must be an array")
    return errors

def validate_live_archive_coverage(live, monthly):
    archived={a.get("id") for data in monthly.values() if isinstance(data,dict) for a in data.get("articles",[]) if isinstance(a,dict)}
    live_ids={a.get("id") for a in live.get("articles",[]) if isinstance(a,dict)}
    return [f"Live story missing from archive: {story_id}" for story_id in sorted(live_ids-archived)]

def validate_archive(index, monthly):
    errors=[]
    if not isinstance(index,dict) or set(index)!={"last_updated","months"}: return ["Archive index root schema invalid"]
    if not isinstance(index["months"],list): return ["Archive index months must be an array"]
    seen=set()
    for entry in index["months"]:
        if set(entry)!={"year","month","path","article_count"}: errors.append("Archive index entry schema invalid"); continue
        key=(entry["year"],entry["month"])
        if key in seen: errors.append(f"Duplicate archive month: {key}")
        seen.add(key)
        path=entry["path"]
        if path not in monthly: errors.append(f"Missing monthly archive: {path}"); continue
        data=monthly[path]
        if not isinstance(data,dict) or set(data)!={"year","month","archived_at","articles"}: errors.append(f"Invalid monthly schema: {path}"); continue
        if data["year"]!=entry["year"] or data["month"]!=entry["month"]: errors.append(f"Month metadata mismatch: {path}")
        if not isinstance(data["articles"],list): errors.append(f"Monthly articles not array: {path}")
        elif len(data["articles"])!=entry["article_count"]: errors.append(f"Article count mismatch: {path}")
    return errors

def main():
    p=argparse.ArgumentParser(); p.add_argument("--live",default=str(ROOT/"news.json")); p.add_argument("--index",default=str(ROOT/"archive/index.json")); p.add_argument("--archive-dir",default=str(ROOT/"archive")); a=p.parse_args()
    live=json.loads(Path(a.live).read_text()); index=json.loads(Path(a.index).read_text())
    monthly={}
    for entry in index.get("months",[]):
        path=Path(a.archive_dir)/entry["path"].split("archive/",1)[-1]
        if path.exists(): monthly[entry["path"]]=json.loads(path.read_text())
    errors=validate_live(live)+validate_archive(index,monthly)+validate_live_archive_coverage(live,monthly)
    print(json.dumps({"valid":not errors,"errors":errors},indent=2)); raise SystemExit(1 if errors else 0)
if __name__=="__main__": main()
