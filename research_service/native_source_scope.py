"""Conservative publication-date scope checks. Pure; no region keyword filter."""
import calendar
import re
from datetime import date,datetime

def _bound(value):
 if value is None or value=='':return None
 if not isinstance(value,str) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}',value):raise ValueError('Date scope requires ISO day bounds')
 return date.fromisoformat(value)

def _publication_interval(source):
 value=source.get('published_at')
 # Never borrow report periods, fiscal years, event dates or fetched_at.
 if source.get('published_at_kind') in ('period','report_period','statistical_period','event_date','retrieved_at'):
  return None,'unknown','not_publication_date'
 if not isinstance(value,str) or not value.strip():return None,'unknown','publication_date_missing'
 value=value.strip()
 try:
  if re.fullmatch(r'\d{4}',value):
   year=int(value);return (date(year,1,1),date(year,12,31)),'year',None
  if re.fullmatch(r'\d{4}[-/]\d{2}',value):
   year,month=map(int,re.split('[-/]',value));return (date(year,month,1),date(year,month,calendar.monthrange(year,month)[1])),'month',None
  if re.fullmatch(r'\d{4}[-/]\d{2}[-/]\d{2}',value):
   day=date.fromisoformat(value.replace('/','-'))
  elif re.fullmatch(r'\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})?',value):
   day=datetime.fromisoformat(value.replace('Z','+00:00')).date()
  else:return None,'unknown','publication_date_ambiguous'
  precision=source.get('published_at_precision') or source.get('publication_date_precision')
  if precision=='year':return (date(day.year,1,1),date(day.year,12,31)),'year',None
  if precision=='month':return (date(day.year,day.month,1),date(day.year,day.month,calendar.monthrange(day.year,day.month)[1])),'month',None
  if precision not in (None,'day','second','datetime'):return None,'unknown','publication_precision_unknown'
  return (day,day),'day',None
 except (ValueError,OverflowError):return None,'unknown','publication_date_invalid'

def evaluate_source_scope(source,date_from=None,date_to=None,region=''):
 """Return include + durable scope metadata; exclude only disjoint known ranges.

 Caller stores result['scope'] on the source and persists excluded decisions as
 events. Source dictionaries are never mutated. Region is recorded, not inferred.
 """
 if not isinstance(source,dict):raise TypeError('Source must be a dictionary')
 start,end=_bound(date_from),_bound(date_to)
 if start and end and start>end:raise ValueError('Reversed date range')
 interval,precision,reason=_publication_interval(source)
 selected=bool(start or end)
 status='unrestricted' if not selected else 'unknown'
 include=True
 if selected and interval:
  first,last=interval
  if (start and last<start) or (end and first>end):status='out_of_range';include=False
  elif (start and first<start) or (end and last>end):status='overlap'
  else:status='in_range'
 return {'include':include,'scope':{'date':{'status':status,'field':'published_at','precision':precision,
          'interval_from':interval[0].isoformat() if interval else None,'interval_to':interval[1].isoformat() if interval else None,
          'requested_from':start.isoformat() if start else None,'requested_to':end.isoformat() if end else None,'reason':reason},
          'region':{'requested':region if isinstance(region,str) else '', 'status':'not_evaluated','filter_applied':False}}}
