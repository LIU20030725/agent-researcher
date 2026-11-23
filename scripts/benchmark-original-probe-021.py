"""One authorized <=16-output-token gateway format diagnostic; no secrets logged."""
import importlib.util,json,sys,time
from pathlib import Path
spec=importlib.util.spec_from_file_location('runner',Path(__file__).with_name('benchmark-original-021.py'));m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
p=m.OUT/'gateway-probe.json'
if p.exists():raise SystemExit('refusing repeat probe')
result={'started_at':m.now(),'model':m.MODEL,'output_limit':16,'requests_reserved':1,'status':'reserved'}
m.write('gateway-probe.json',result)
try:
 import httpx
 key=m.decrypt_key();cfg=json.loads((m.ROOT/'work/model-config.local.json').read_text(encoding='utf-8-sig'))
 response=httpx.post(cfg['base_url']+'/chat/completions',headers={'Authorization':'Bearer '+key},json={'model':m.MODEL,'messages':[{'role':'user','content':'Reply OK.'}],'max_tokens':16,'stream':False},timeout=60,follow_redirects=False)
 result.update(http_status=response.status_code,status='response')
 try:
  data=response.json();result['usage']=data.get('usage');result['response_keys']=list(data)
  result['choices']=[{'finish_reason':x.get('finish_reason'),'message_keys':list(x.get('message',{})), 'content':x.get('message',{}).get('content'),'reasoning_chars':len(x.get('message',{}).get('reasoning_content') or '')} for x in data.get('choices',[])]
 except Exception as e:result['parse_error_type']=type(e).__name__
except BaseException as e:result.update(status='failed',error_type=type(e).__name__)
result['finished_at']=m.now();m.write('gateway-probe.json',result)
print(json.dumps(result,ensure_ascii=False))
