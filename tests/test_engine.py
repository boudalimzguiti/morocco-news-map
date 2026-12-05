import json, sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from engine.collector import match_localities, parse_date, entry_link
import xml.etree.ElementTree as ET
from engine.validate import validate_live, validate_archive, validate_coverage, validate_live_archive_coverage, is_within_live_window, ARTICLE_FIELDS
import datetime as dt
ROOT=Path(__file__).resolve().parents[1]
class EngineTests(unittest.TestCase):
    def test_all_12_regions_present(self):
        data=json.loads((ROOT/'config/regions.json').read_text()); self.assertEqual(len(data['regions']),12)
        self.assertTrue(all(r['localities'] for r in data['regions']))
    def test_arabic_and_latin_locality_aliases(self):
        data=json.loads((ROOT/'config/regions.json').read_text())
        self.assertTrue(match_localities('مشروع جديد في مدينة طنجة',data))
        self.assertTrue(match_localities('Local project in Tangier',data))
    def test_date_parsing(self):
        self.assertIsNotNone(parse_date('2026-12-01T10:00:00Z'))
        self.assertIsNone(parse_date('not a date'))
    def test_atom_link_extraction(self):
        node=ET.fromstring('<entry xmlns="http://www.w3.org/2005/Atom"><link href="https://example.org/story" /></entry>')
        self.assertEqual(entry_link(node),'https://example.org/story')
    def test_live_schema_fixture(self):
        a={k:'x' for k in ARTICLE_FIELDS}; a.update(lat=33.5,lng=-7.6,date='2026-12-01',category='Society',url='https://example.org/story')
        self.assertEqual(validate_live({'last_updated':'2026-12-01T00:00:00Z','articles':[a]}),[])
    def test_reject_duplicate_id(self):
        a={k:'x' for k in ARTICLE_FIELDS}; a.update(lat=33.5,lng=-7.6,date='2026-12-01',category='Society',url='https://example.org/story')
        self.assertTrue(any('duplicate id' in x for x in validate_live({'last_updated':'x','articles':[a,a]})))
    def test_reject_bad_category_and_coordinates(self):
        a={k:'x' for k in ARTICLE_FIELDS}; a.update(lat=999,lng=-7.6,date='2026-12-01',category='Other',url='https://example.org/story')
        errors=validate_live({'last_updated':'x','articles':[a]}); self.assertTrue(any('category' in x for x in errors)); self.assertTrue(any('latitude' in x for x in errors))
    def test_archive_index_and_monthly_count(self):
        idx={'last_updated':'x','months':[{'year':2026,'month':12,'path':'archive/2026/12.json','article_count':1}]}
        mon={'archive/2026/12.json':{'year':2026,'month':12,'archived_at':'x','articles':[{'id':'a'}]}}
        self.assertEqual(validate_archive(idx,mon),[])
        mon['archive/2026/12.json']['articles']=[]; self.assertTrue(validate_archive(idx,mon))
    def test_missing_archive_is_error(self):
        idx={'last_updated':'x','months':[{'year':2026,'month':12,'path':'archive/2026/12.json','article_count':0}]}
        self.assertTrue(validate_archive(idx,{}))
    def test_live_retention_window_three_days(self):
        now=dt.datetime(2026,12,5,tzinfo=dt.timezone.utc)
        self.assertTrue(is_within_live_window('2026-12-03T00:00:00Z',now))
        self.assertFalse(is_within_live_window('2026-12-01T00:00:00Z',now))
    def test_coverage_requires_explicit_region_feed_scope(self):
        row={'source_id':'s','coverage_level':'regional_feed_poll','region_id':'r','method':'rss_feed','language':'fr','success':True,'locality_search_completed':False,'locality_hits':['Rabat']}
        self.assertEqual(validate_coverage([row]),[])
        self.assertTrue(validate_coverage([{'source_id':'s','region_id':'r','method':'rss_feed','language':'fr','success':True}]))
        broad={'source_id':'national','coverage_level':'national_feed_poll','scope_region_ids':['r1','r2'],'method':'rss_feed','language':'ar','success':True,'locality_search_completed':False}
        self.assertEqual(validate_coverage([broad]),[])
    def test_regional_feed_cannot_claim_municipality_search(self):
        row={'source_id':'s','coverage_level':'regional_feed_poll','region_id':'r','method':'rss_feed','language':'fr','success':True,'locality_search_completed':True}
        self.assertTrue(any('cannot claim municipality' in e for e in validate_coverage([row])))
    def test_failed_poll_needs_error(self):
        row={'source_id':'s','coverage_level':'regional_feed_poll','region_id':'r','method':'rss_feed','language':'es','success':False,'locality_search_completed':False}
        self.assertTrue(validate_coverage([row]))
    def test_live_stories_must_exist_in_archive_fixture(self):
        live={'articles':[{'id':'live-1'}]}
        monthly={'archive/2026/12.json':{'articles':[{'id':'live-1'}]}}
        self.assertEqual(validate_live_archive_coverage(live,monthly),[])
        self.assertTrue(validate_live_archive_coverage(live,{}))
if __name__=='__main__': unittest.main()
