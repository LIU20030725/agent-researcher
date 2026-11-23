import httpx,copy,html
checks=[];ids=config['fixture_ids']
async def selfcheck():
 async with m.app.router.lifespan_context(m.app),httpx.AsyncClient(transport=httpx.ASGITransport(app=m.app),base_url='http://127.0.0.1:8773') as c:
  async def post(path,payload,status=200):
   r=await c.post('/api/'+path,json=payload);assert r.status_code==status,(r.status_code,r.text);return r.json()
  async def settle(t):
   worker=m.service.workers.get(t['task_id'])
   if worker:await worker
   return m.store.get(t['task_id'])
  async def check(name,fn):
   try:details=await fn();checks.append({'name':name,'status':'pass','details':details})
   except Exception:checks.append({'name':name,'status':'fail','error':traceback.format_exc()})
  async def history():
   for identifier in ids.values():
    try:t=m.store.get(identifier)
    except KeyError:continue
    def walk(v):
     if isinstance(v,dict):
      for k,x in v.items():
       if k=='task_id':assert x==identifier,(identifier,x)
       walk(x)
     if isinstance(v,list):
      for x in v:walk(x)
    walk(t)
   return 'all nested task_id references bind own cloned task'
  await check('Normalized historical task and citation identities',history)
  async def display_fixtures():
   h=(await c.get('/api/research/'+ids['host_provenance'])).json();assert h['brief']['host_discovery']['accounting']['underlying_provider_requests'] is None;assert h['calls_reserved']==1
   x=(await c.get('/api/research/'+ids['hostile_text'])).json();assert '<script>' in x['report']
   t=m.store.get(ids['after_sources_resume']);assert len(t['documents'])==2 and any(len(r['documents'])==1 for r in t['revisions'])
   return 'host unknown accounting and hostile text delivered as JSON; one-doc history/two-doc current differ; sanitizer requires real browser'
  await check('Provenance hostile text and distinct historical evidence fixtures',display_fixtures)
  async def questions():
   path='clarifications/'+ids['questions_draft'];d=(await c.get('/api/'+path)).json();assert d['status']=='needs_input';e={'channel':'direct_ui','reference':'offline085','user_text':'模拟回答'}
   out=await post(path+'/update',{'expected_version':d['version'],'answers':[{'id':'q1','resolution':'needs_followup','evidence':e}]});assert out['status']=='needs_input'
   out=await post(path+'/update',{'expected_version':out['version'],'answers':[{'id':'q1','resolution':'resolved','evidence':e}],'accept_assumptions':[{'id':'a1','resolution':'resolved','evidence':e}]});assert out['status']=='ready'
   await post(path+'/update',{'expected_version':1},409)
   return 'needs_followup -> resolved+accepted -> ready; stale version409'
  await check('Questions assumptions and real optimistic version conflict',questions)
  async def failure():
   path='clarifications/'+ids['ready_draft'];d=(await c.get('/api/'+path)).json();b=copy.deepcopy(d['brief']);b['purpose']='[SIMULATE_503]';await post(path+'/update',{'expected_version':d['version'],'brief':b},503);after=(await c.get('/api/'+path)).json();assert after['version']==d['version'];return 'injected503 no mutation; UI input retention still needs browser'
  await check('Deterministic backend failure before mutation',failure)
  async def model(key,mode):
   identifier=ids[key];old=m.store.get(identifier);t=await settle(await post('research/'+identifier+'/resume',{'mode':mode,'model_call_limit':1}));assert t['calls_reserved']==old['calls_reserved'];assert t['model_run']['engine']=='DETERMINISTIC_TEST_FAKE';assert t['model_run']['status']=='success';assert t['assessment_run']['result']['fact_verified'] is False
   if mode=='assessment':assert t['report']==old['report']
   return {'mode':mode,'reserved_source_delta':t['calls_reserved']-old['calls_reserved'],'fake_model_status':t['model_run']['status']}
  await check('Report-only deterministic fake resume',lambda:model('report_resume','report'))
  await check('Assessment-only deterministic fake preserves report',lambda:model('assessment_resume','assessment'))
  async def modelfail():
   t=await settle(await post('research/'+ids['model_failure']+'/resume',{'mode':'report','model_call_limit':1}));assert t['model_run']['status']=='failed';return 'fake failure persisted, no real model'
  await check('Model failure branch',modelfail)
  async def modelcancel():
   identifier=ids['model_cancel'];await post('research/'+identifier+'/resume',{'mode':'report','model_call_limit':1})
   for _ in range(100):
    if any(e['task_id']==identifier for e in model_events):break
    await asyncio.sleep(.01)
   assert any(e['task_id']==identifier for e in model_events)
   t=await post('research/'+identifier+'/cancel',{});assert t['status']=='cancelled' and t['model_run']['status']=='unknown';return 'cancel while fake model sleeping; unknown retained'
  await check('Running model cancellation',modelcancel)
  async def sources():
   brief={'query':'【离线模拟085】source','sources':['web'],'source_urls':['https://example.com/fixture085'],'max_source_calls':1,'generate_report':False}
   t=await settle(await post('research',brief,202));assert len(t['documents'])==1;tid=t['task_id'];t=await post('research/'+tid+'/revise',{'hard_conditions':[],'additional_source_urls':['https://example.com/new085'],'additional_source_calls':0});assert t['url_ingestion'][-1]['attempts']==[];t=await settle(await post('research/'+tid+'/resume',{'mode':'sources','additional_source_calls':1}));assert t['calls_reserved']==2 and len(t['documents'])==2
   brief['source_urls']=['https://example.com/fail'];t=await settle(await post('research',brief,202));assert any(r['status']=='failed' for r in t['source_runs'])
   brief['source_urls']=['https://example.com/slow'];t=await post('research',brief,202);tid=t['task_id']
   for _ in range(100):
    if m.store.get(tid)['calls_reserved']:break
    await asyncio.sleep(.01)
   t=await post('research/'+tid+'/cancel',{});assert t['status']=='cancelled';return 'synthetic source success, queued zero-budget, explicit resume, failure and cancellation'
  await check('Actual source protocol with synthetic transport only',sources)
  async def denied():
   await post('research',{'query':'no','local_files':['C:/private'],'sources':['local']},422)
   await post('research',{'query':'no','sources':['youtube'],'max_source_calls':1},422)
   return 'local files and non-web positive dispatch rejected'
  await check('Fixture external source and file guards',denied)
asyncio.run(selfcheck())
result={'freeze':config['backend_freeze'],'fixture_config':str(config_path),'selfcheck_database':config['database'],'checks':checks,'unmocked_network_attempts':network_attempts,'fake_model_events':model_events,'scope':'Actual ASGI/service/SQLite on COPY of prepared fixture DB; deterministic source transport and model function; no server/browser/live provider. No real model/provenance truth claim.'}
(ROOT/'reports/testing-cua-fixture-085.json').write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding='utf8');(ROOT/'reports/testing-cua-fixture-085.html').write_text('<!doctype html><meta charset="utf-8"><h1>085 可手动启动隔离夹具自检</h1><p>预期：真实本地协议运行，来源和模型全部确定性模拟；保留交付库初态。实际逐组如下。无服务监听或浏览器操作。</p><pre>'+html.escape(json.dumps(result,ensure_ascii=False,indent=2))+'</pre>',encoding='utf8');print(json.dumps({'passed':sum(x['status']=='pass' for x in checks),'failed':[x for x in checks if x['status']=='fail'],'network_attempts':network_attempts}));m.store.db.close()
