import json,os,runpy,sys
from pathlib import Path
runpy.run_path(str(Path(__file__).resolve().parents[1]/'assessment_worker_harness/sitecustomize.py'))
import httpx
original_post=httpx.AsyncClient.post
native=[]
def profile(frame,event,arg):
    if event=='return' and frame.f_code.co_name in ('generate_report_prompt','generate_resource_report_prompt') and isinstance(arg,str):
        native.append({'function':frame.f_code.co_name,'file':frame.f_code.co_filename,'text':arg})
sys.setprofile(profile)
async def capture(self,url,**kw):
    with Path(os.environ['TEST_CAPTURE']).open('a',encoding='utf-8') as out:
        out.write(json.dumps({'messages':kw['json']['messages'],'native_prompts':list(native),'modules':{k:getattr(sys.modules.get(k),'__file__',None) for k in ('gpt_researcher','gpt_researcher.prompts','research_service.gptr_worker')}},ensure_ascii=False)+'\n')
    return await original_post(self,url,**kw)
httpx.AsyncClient.post=capture
