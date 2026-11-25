import sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from research_service.native_source_scope import evaluate_source_scope as check
class Scope(unittest.TestCase):
 def test_day_bounds(self):
  for stamp,keep in [('2024-01-01',True),('2024-12-31',True),('2023-12-31',False),('2025-01-01',False),('2024-01-01T00:30:00+08:00',True)]:self.assertEqual(check({'published_at':stamp},'2024-01-01','2024-12-31')['include'],keep)
 def test_partial_dates(self):
  for stamp in ('2024','2024-02','2024/02'):
   result=check({'published_at':stamp},'2024-02-15','2024-02-16');self.assertTrue(result['include']);self.assertEqual(result['scope']['date']['status'],'overlap')
  self.assertFalse(check({'published_at':'2023'},'2024-01-01')['include'])
  row=check({'published_at':'2024-02'},'2024-01-01','2024-12-31');self.assertEqual(row['scope']['date']['interval_to'],'2024-02-29')
 def test_precision_does_not_invent_day(self):
  row=check({'published_at':'2024-01-01','published_at_precision':'year'},'2024-12-01');self.assertEqual(row['scope']['date']['status'],'overlap');self.assertTrue(row['include'])
 def test_unknown_period_and_ambiguous(self):
  for source in ({'period':'2020'},{'published_at':'2020','published_at_kind':'statistical_period'},{'published_at':'01/02/2020'},{'published_at':'2024-02-30'},{'published_at':1700000000},{}):
   row=check(source,'2024-01-01');self.assertTrue(row['include']);self.assertEqual(row['scope']['date']['status'],'unknown')
 def test_no_region_guess_or_mutation(self):
  source={'published_at':'2024','title':'European data'};copy=dict(source)
  row=check(source,region='中国');self.assertTrue(row['include']);self.assertEqual(row['scope']['date']['status'],'unrestricted');self.assertFalse(row['scope']['region']['filter_applied']);self.assertEqual(source,copy)
 def test_invalid_plan(self):
  for start,end in [('2024','2025-01-01'),('2024-02-30',None),('2025-01-01','2024-01-01')]:
   with self.assertRaises(ValueError):check({},start,end)
if __name__=='__main__':unittest.main()
