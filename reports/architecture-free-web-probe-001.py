import asyncio,time,json,hashlib
from datetime import datetime,timezone
from pathlib import Path
import httpx
from bs4 import BeautifulSoup
from urllib.parse import urlencode
query='industrial visual inspection open source'
# Three explicit unauthenticated requests. Reuse the previously recorded local proxy;
# no environment proxy/credentials, no redirects/retries/cookies/challenge actions.
probes=[('bing_rss_cn','https://cn.bing.com/search?'+urlencode({'q':query,'format':'rss'}),None),('bing_rss_existing_proxy','https://www.bing.com/search?'+urlencode({'q':query,'format':'rss'}),'http://127.0.0.1:4780'),('searx_existing_proxy','https://searx.be/search?'+urlencode({'q':query,'format':'json'}),'http://127.0.0.1:4780')]
async def one(name,url,proxy):
 result={'name':name,'url':url,'proxy':proxy,'started':datetime.now(timezone.utc).isoformat(),'retries':0,'redirects_followed':0};start=time.monotonic()
 async def fetch():
  async with httpx.AsyncClient(proxy=proxy,trust_env=False,follow_redirects=False,timeout=9,headers={'Accept-Encoding':'identity','User-Agent':'ResearchAudit/1.0'}) as c:
   async with c.stream('GET',url) as r:
    body=bytearray()
    async for chunk in r.aiter_bytes():
     body.extend(chunk)
     if len(body)>600000:raise ValueError('response size limit')
    result.update(status=r.status_code,content_type=r.headers.get('content-type'),location=r.headers.get('location'),bytes=len(body),sha256=hashlib.sha256(body).hexdigest())
    text=body.decode('utf-8',errors='replace');samples=[]
    if 'rss' in name and '<rss' in text:
     import xml.etree.ElementTree as ET
     for x in ET.fromstring(text).findall('./channel/item')[:5]:samples.append({k:x.findtext(k) for k in ['title','link','description']})
    elif r.status_code==200:
     try:
      parsed=json.loads(text)
      for x in parsed.get('results',[])[:5]:samples.append({k:x.get(k) for k in ['title','url','content']})
     except (ValueError,AttributeError):pass
    result['results']=samples
    if not samples:result['response_text_excerpt']=BeautifulSoup(text,'html.parser').get_text(' ',strip=True)[:600]
 try:await asyncio.wait_for(fetch(),timeout=10)
 except Exception as e:result['error']=type(e).__name__
 result['elapsed_seconds']=round(time.monotonic()-start,3)
 return result
async def main():
 start=time.monotonic();results=await asyncio.gather(*(one(*p) for p in probes));record={'query':query,'maximum_requests':3,'actual_requests_attempted':3,'model_calls':0,'total_wall_seconds':round(time.monotonic()-start,3),'results':results};Path('reports/architecture-free-web-probe-001.json').write_text(json.dumps(record,ensure_ascii=False,indent=2),encoding='utf-8');print(json.dumps(record,ensure_ascii=False,indent=2))
asyncio.run(main())
