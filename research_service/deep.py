"""Thin bounded adapter retaining original DeepResearchSkill recursion/parsers."""
import asyncio
import copy
import json
import os
import sys
from contextvars import ContextVar
from pathlib import Path
from .detailed import DetailedStop, stage_context, source_hash, private_parser_diagnostics, install_single_dispatch

CONFIG = {'depth': 2, 'breadth': 1, 'concurrency': 1}
STAGES = [('research_plan','root'), ('queries','root'), ('planning','root/q1'), ('learnings','root/q1'),
          ('queries','root/q1'), ('planning','root/q1/q1'), ('learnings','root/q1/q1'),
          ('planning','root/q1/q2'), ('learnings','root/q1/q2')]
QUERY_NODES = ['root/q1', 'root/q1/q1', 'root/q1/q2']
_scope = ContextVar('deep_scope', default='root')
_query_node = ContextVar('deep_query_node', default=None)


def parent(node):
    return node.rsplit('/', 1)[0] if '/' in node else None


class DeepDraft:
    def __init__(self, payload, dispatcher):
        self.payload, self.dispatcher = payload, dispatcher
        self.value = dict(schema_version=2, task_id=payload.get('source_task_id'), revision_id=payload.get('source_revision_id'),
            report_type='deep', config=dict(CONFIG), source_hash=source_hash(payload), complete_report=False, resumable=False,
            completed_stages=[], ledger_indices=[], queries=[], learnings=[], questions_origin='model_generated_not_user_confirmed')

    def save(self, stage, node):
        index = len(self.value['completed_stages'])
        if (stage,node) != STAGES[index] or len(self.dispatcher.ledger) != index+1:
            raise DetailedStop('deep_stage_order_invalid')
        record = self.dispatcher.ledger[index]
        if record['status'] != 'success':
            raise DetailedStop('deep_stage_dispatch_incomplete')
        self.value['completed_stages'].append(dict(stage_id=stage,node_id=node,parent_id=parent(node),ledger_index=index))
        self.value['ledger_indices'].append(index)
        raw = json.dumps(self.value,ensure_ascii=False).encode('utf-8')
        if len(raw)>2_000_000:raise DetailedStop('deep_draft_size_limit')
        if self.payload.get('ledger_path'):
            path=Path(self.payload['ledger_path']).with_suffix('.draft.json');tmp=path.with_suffix('.tmp')
            with tmp.open('xb') as stream:
                stream.write(raw);stream.flush();os.fsync(stream.fileno())
            os.replace(tmp,path)


async def run_deep(payload, dispatcher, original, retriever, role, tone, events, group_context):
    import gpt_researcher
    import gpt_researcher.skills.deep_research as upstream
    from gpt_researcher.context.lexical import rank_written_sections
    # Load original modules before replacing their already-imported completion aliases.
    install_single_dispatch(dispatcher)
    checkpoint=DeepDraft(payload,dispatcher);instances=[];scopes=[];planned={};allocated={};seen_queries=set()
    urls={d['url'] for d in payload['documents']}
    doc_urls={d['document_id']:d['url'] for d in payload['documents']}
    source_ids={u:[d['document_id'] for d in payload['documents'] if d['url']==u] for u in urls}
    original_parser=upstream.parse_research_results_response
    def checked_parser(response, num_learnings):
        # Preserve original json_repair and line fallback parser. Reject its numeric/object coercions.
        parsed=original_parser(response,num_learnings)
        raw=upstream._load_repaired_json(response)
        if isinstance(raw,dict) and isinstance(raw.get('learnings'),list):
            for item in raw['learnings']:
                value=(item.get('insight') or item.get('learning')) if isinstance(item,dict) else item
                citation=(item.get('sourceUrl') or item.get('citation') or '') if isinstance(item,dict) else ''
                if not isinstance(value,str) or not isinstance(citation,str):raise DetailedStop('deep_learning_shape_invalid')
        return parsed
    upstream.parse_research_results_response=checked_parser

    async def stage(name,node,method,*args,validate=None,**kwargs):
        token=stage_context.set(dict(stage_id=name,node_id=node,parent_id=parent(node)))
        try:
            if dispatcher.failed or len(checkpoint.value['completed_stages'])>=9 or STAGES[len(checkpoint.value['completed_stages'])]!=(name,node):
                raise DetailedStop('deep_stage_order_invalid')
            value=await method(*args,**kwargs)
            if dispatcher.failed:raise DetailedStop('deep_dispatch_failed')
            if validate:value=validate(value)
            checkpoint.save(name,node)
            return value
        except (Exception,DetailedStop):
            dispatcher.failed=True
            # Cancel waiting siblings before this coroutine releases its semaphore.
            # The outer boundary awaits every pending task before returning.
            for pending in spawned:
                if pending is not asyncio.current_task() and not pending.done():
                    pending.cancel()
            raise DetailedStop('deep_stage_invalid_or_failed') from None
        finally:stage_context.reset(token)

    class ControlledResearcher(original):
        def __init__(self,*args,**kwargs):
            if dispatcher.failed:raise DetailedStop('deep_stopped')
            if not instances:node='root'
            else:
                scope=_scope.get();index=allocated.get(scope,0);queue=planned.get(scope,[])
                if index>=len(queue) or len(instances)>=4:raise DetailedStop('deep_unplanned_researcher')
                entry=queue[index]
                if kwargs.get('query')!=entry['query']:raise DetailedStop('deep_query_mismatch')
                node=entry['node_id'];allocated[scope]=index+1;_query_node.set(node)
            kwargs.update(agent='Research Analyst',role=role,mcp_strategy='disabled',mcp_configs=[],source_urls=[],document_urls=[],
                query_domains=payload['brief'].get('query_domains',[]),verbose=False)
            super().__init__(*args,**kwargs)
            self.node_id=node;instances.append(self)
            self.add_costs=lambda *a,**kw:None
            if self.retrievers!=[retriever] or self.cfg.context_filter!='keyword' or self.cfg.image_generation_enabled:
                raise DetailedStop('deep_instance_configuration_invalid')
        async def conduct_research(self,*a,**kw):
            if self.node_id=='root':return await super().conduct_research(*a,**kw)
            def valid(value):
                if not value:raise DetailedStop('deep_empty_source_context')
                return value
            return await stage('planning',self.node_id,super().conduct_research,*a,validate=valid,**kw)
        async def get_similar_written_contents_by_draft_section_titles(self,topic,titles,contents,max_results=10):
            return rank_written_sections(' '.join([topic,*titles]),contents,max_results=max_results)

    class ControlledDeepSkill(upstream.DeepResearchSkill):
        def __init__(self,researcher):
            super().__init__(researcher);self.breadth=1;self.depth=2;self.concurrency_limit=1
        async def generate_research_plan(self,*a,**kw):
            def valid(value):
                if not isinstance(value,list) or not value or any(not isinstance(q,str) or not q.strip() for q in value):raise DetailedStop('deep_plan_empty')
                return value
            return await stage('research_plan','root',super().generate_research_plan,*a,validate=valid,**kw)
        async def generate_search_queries(self,query,num_queries=3):
            scope=_scope.get();expected=1 if scope=='root' else 2
            def valid(value):
                if num_queries!=expected or not isinstance(value,list) or len(value)!=expected:raise DetailedStop('deep_query_count_invalid')
                entries=[]
                for index,q in enumerate(value,1):
                    if not isinstance(q,dict) or any(not isinstance(q.get(k),str) or not q[k].strip() or len(q[k])>20000 for k in ('query','researchGoal')):raise DetailedStop('deep_query_invalid')
                    if q['query'] in seen_queries:raise DetailedStop('deep_query_duplicate')
                    seen_queries.add(q['query']);entries.append(dict(node_id=scope+'/q'+str(index),parent_id=scope,query=q['query'],research_goal=q['researchGoal']))
                planned[scope]=entries;checkpoint.value['queries'].extend(copy.deepcopy(entries));return value
            return await stage('queries',scope,super().generate_search_queries,query,num_queries,validate=valid)
        async def process_research_results(self,query,context,num_learnings=3):
            node=_query_node.get()
            entry=next((q for q in checkpoint.value['queries'] if q['node_id']==node),None)
            if not entry or entry['query']!=query:raise DetailedStop('deep_learning_node_invalid')
            def valid(value):
                if not isinstance(value,dict):raise DetailedStop('deep_learning_invalid')
                entries=[];citations={};omitted=0
                for text in value.get('learnings',[]):
                    citation=value.get('citations',{}).get(text)
                    url=doc_urls.get(citation,citation)
                    if not isinstance(text,str) or not text.strip() or len(text)>100000 or url not in urls:
                        omitted+=1;continue
                    citations[text]=url;entries.append(dict(text=text,source_url=url,document_ids=source_ids[url]))
                follow=value.get('followUpQuestions',[])
                if not entries or not isinstance(follow,list) or any(not isinstance(q,str) or not q.strip() or len(q)>20000 for q in follow) or (node=='root/q1' and not follow):
                    raise DetailedStop('deep_no_cited_learning_or_followup')
                checkpoint.value['learnings'].append(dict(node_id=node,entries=entries,follow_up_questions=follow,omitted_unverified_count=omitted))
                return dict(learnings=[e['text'] for e in entries],citations=citations,followUpQuestions=follow)
            return await stage('learnings',node,super().process_research_results,query,context,num_learnings,validate=valid)
        async def deep_research(self,query,breadth,depth,**kwargs):
            scope='root' if depth==2 else 'root/q1'
            if (scope,depth,breadth) not in [('root',2,1),('root/q1',1,2)] or scope in scopes:raise DetailedStop('deep_recursion_invalid')
            scopes.append(scope);token=_scope.set(scope)
            try:
                result=await super().deep_research(query,breadth,depth,**kwargs)
                if len(checkpoint.value['completed_stages'])!=9:raise DetailedStop('deep_incomplete_branch')
                return result
            finally:_scope.reset(token)

    previous_researcher=gpt_researcher.GPTResearcher
    loop=asyncio.get_running_loop();previous_factory=loop.get_task_factory();spawned=set()
    def task_factory(loop,coro,context=None):
        task=previous_factory(loop,coro,context=context) if previous_factory else asyncio.Task(coro,loop=loop,context=context)
        spawned.add(task);return task
    loop.set_task_factory(task_factory);gpt_researcher.GPTResearcher=ControlledResearcher
    try:
        # Original Deep prints queries/learnings and caught exceptions; discard diagnostics for the entire algorithm.
        with private_parser_diagnostics():
            try:
                root=ControlledResearcher(query=payload['brief']['query']+'\nRequirements: '+json.dumps(payload['brief'],ensure_ascii=False),
                    report_type='deep',report_source='web',tone=tone,websocket=events)
                root.deep_researcher=ControlledDeepSkill(root)
                await root.conduct_research()
                if scopes!=['root','root/q1'] or len(instances)!=4 or len(checkpoint.value['learnings'])!=3 or dispatcher.failed:
                    raise DetailedStop('deep_incomplete_tree')
                root.context += '\n'+group_context+'\nClarifying questions and automatic answers were model workflow steps, not user confirmations. Learnings remain unverified.'
                token=stage_context.set(dict(stage_id='final_report',node_id='root',parent_id=None))
                try:report=await root.write_report()
                finally:stage_context.reset(token)
                if dispatcher.failed or not isinstance(report,str) or not report.strip() or len(dispatcher.ledger)!=10:raise DetailedStop('deep_final_report_incomplete')
                return report,checkpoint.value
            except BaseException:
                dispatcher.failed=True
                pending=[t for t in spawned if not t.done() and t is not asyncio.current_task()]
                for task in pending:task.cancel()
                await asyncio.gather(*pending,return_exceptions=True)
                raise
    except asyncio.CancelledError:raise
    except (Exception,DetailedStop):
        sys.stderr.write('deep_execution_invalid_or_failed\n')
        raise DetailedStop('deep_execution_invalid_or_failed') from None
    finally:
        loop.set_task_factory(previous_factory);gpt_researcher.GPTResearcher=previous_researcher;upstream.parse_research_results_response=original_parser

def validate_deep_draft(value, task, payload, journal):
    """Display-only schema2: fixed tree prefix bound to successful durable calls."""
    keys={'schema_version','task_id','revision_id','report_type','config','source_hash','complete_report','resumable',
          'completed_stages','ledger_indices','queries','learnings','questions_origin'}
    if not isinstance(value,dict) or set(value)!=keys:return None
    if type(value['schema_version']) is not int or value['schema_version']!=2 or value['report_type']!='deep' or task['brief'].get('report_type')!='deep':return None
    if value['task_id']!=task['task_id'] or type(value['revision_id']) is not int or value['revision_id']!=task['revision_id']:return None
    if value['complete_report'] is not False or value['resumable'] is not False or value['questions_origin']!='model_generated_not_user_confirmed':return None
    config=value['config']
    if not isinstance(config,dict) or set(config)!=set(CONFIG) or any(type(config[k]) is not int or config[k]!=v or type(task['brief'].get('deep_'+k,v)) is not int or task['brief'].get('deep_'+k,v)!=v for k,v in CONFIG.items()):return None
    if value['source_hash']!=source_hash(payload):return None
    stages=value['completed_stages']
    if not isinstance(stages,list) or not 1<=len(stages)<=9:return None
    n=len(stages)
    for index,(stage,node) in enumerate(STAGES[:n]):
        expected=dict(stage_id=stage,node_id=node,parent_id=parent(node),ledger_index=index)
        if not isinstance(stages[index],dict) or stages[index]!=expected or type(stages[index].get('ledger_index')) is not int:return None
        record=next((r for r in journal if type(r.get('index')) is int and r['index']==index),None)
        if not record or record.get('status')!='success' or any(record.get(k)!=expected[k] for k in ('stage_id','node_id','parent_id')):return None
    if not isinstance(value['ledger_indices'],list) or value['ledger_indices']!=list(range(n)) or any(type(i) is not int for i in value['ledger_indices']):return None
    queries=value['queries'];nodes=QUERY_NODES[:0 if n<2 else 1 if n<5 else 3]
    if not isinstance(queries,list) or len(queries)!=len(nodes):return None
    for q,node in zip(queries,nodes):
        if not isinstance(q,dict) or set(q)!={'node_id','parent_id','query','research_goal'} or q['node_id']!=node or q['parent_id']!=parent(node):return None
        if any(not isinstance(q[k],str) or not q[k].strip() or len(q[k])>20000 for k in ('query','research_goal')):return None
    if len({q['query'] for q in queries})!=len(queries):return None
    learned=value['learnings'];learned_nodes=[node for stage,node in STAGES[:n] if stage=='learnings']
    if not isinstance(learned,list) or len(learned)!=len(learned_nodes):return None
    urls={d['url'] for d in payload['documents']}
    for item,node in zip(learned,learned_nodes):
        if not isinstance(item,dict) or set(item)!={'node_id','entries','follow_up_questions','omitted_unverified_count'} or item['node_id']!=node:return None
        entries=item['entries'];follow=item['follow_up_questions']
        if not isinstance(entries,list) or not 1<=len(entries)<=3 or type(item['omitted_unverified_count']) is not int or not 0<=item['omitted_unverified_count']<=3:return None
        if not isinstance(follow,list) or len(follow)>3 or (node=='root/q1' and not follow) or any(not isinstance(q,str) or not q.strip() or len(q)>20000 for q in follow):return None
        for entry in entries:
            if not isinstance(entry,dict) or set(entry)!={'text','source_url','document_ids'} or not isinstance(entry['text'],str) or not entry['text'].strip() or len(entry['text'])>100000:return None
            if not isinstance(entry['source_url'],str) or entry['source_url'] not in urls:return None
            if entry['document_ids']!=[d['document_id'] for d in payload['documents'] if d['url']==entry['source_url']]:return None
    return value
