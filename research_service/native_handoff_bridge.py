"""MCP Apps bridge for the existing Next plan page; host-scoped messages only."""
import json
import re
import uuid
from mcp import types
from mcp.server.fastmcp import FastMCP, Context
from mcp.types import ToolAnnotations
def native_id(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{32}', value):
        raise ValueError('Invalid draft id.')
    return value


def request(path, data=None):
    from .mcp_server import request as service_request
    return service_request(path, data)

URI = 'ui://agent-researcher/research-plan-v5'
from .native_preview import preview_origin
ORIGIN = preview_origin()

def prepare_payload(draft_id, version, expected_hash):
    native_id(draft_id)
    if type(version) is not int or version < 1 or not isinstance(expected_hash, str) or not re.fullmatch('[a-f0-9]{64}', expected_hash):
        raise ValueError('Invalid saved draft reference.')
    saved = request('/api/native/drafts/' + draft_id)
    if saved['version'] != version or saved['plan_hash'] != expected_hash:
        raise ValueError('Draft changed; reload the saved plan before sending.')
    return {'draft_id': draft_id, 'version': version, 'hash': expected_hash,
            'message': '请在当前会话继续完善这份研究方案。先读取最新持久化草稿，保留用户手选的平台、深度、时间和地域；版本变更时重新核对，不启动调研。\n草稿：'+draft_id+'\n版本：'+str(version)+'\n方案 hash：'+expected_hash+'\n研究问题：'+str(saved['plan']['query'])}

HTML = r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Agent Researcher</title><style>body{margin:0;background:#f6f1e5;color:#29251e;font:14px/1.5 system-ui}.handoff{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:10px 20px;border-bottom:1px solid #d8ccb5}button{font:inherit;background:#f8f3e8;border:1px solid #bdae93;padding:6px 14px;color:#8e4028;cursor:pointer}button:disabled{opacity:.5;cursor:default}iframe{display:block;width:100%;height:85vh;border:0}</style><div class="handoff"><span id="status">正在连接当前会话</span></div><iframe id="plan" title="研究方案"></iframe><script>
(()=>{'use strict';
 const ORIGIN='http://127.0.0.1:3100',frame=document.getElementById('plan'),label=document.getElementById('status');
 const card=document.createElement('section');card.hidden=true;card.style.cssText='margin:24px;padding:28px;border:1px solid #d8ccb5;background:#faf6ec';frame.after(card);
 const cardTitle=document.createElement('h2'),cardHeader=document.createElement('div'),sendButton=document.createElement('button'),summary=document.createElement('div'),outline=document.createElement('ol'),editButton=document.createElement('button'),retryButton=document.createElement('button');
 cardHeader.style.cssText='display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap';cardTitle.style.cssText='font:400 25px/1.5 Georgia,serif;margin:0';sendButton.textContent='发送给 Codex';editButton.textContent='编辑完整方案';cardHeader.append(cardTitle,sendButton);card.append(cardHeader,summary,outline,editButton);
 retryButton.textContent='重试读取';retryButton.hidden=true;card.append(retryButton);
 const pending=new Map(),attempts=new Map();let hostReady=false,canSend=false,bound=null,hostOrigin=null,state=null,inflight=false,lastState=0,everFrame=false,fallbackActive=false,fallbackLoading=false,readError='',homeMode=false;
 const target=()=>hostOrigin&&hostOrigin!=='null'?hostOrigin:'*';
 function rpc(method,params){return new Promise((resolve,reject)=>{const id=crypto.randomUUID();const timer=setTimeout(()=>{pending.delete(id);reject(new Error('timeout'));},12000);pending.set(id,{resolve,reject,timer});window.parent.postMessage({jsonrpc:'2.0',id,method,params},target());});}
 function notify(method,params){window.parent.postMessage({jsonrpc:'2.0',method,params},target());}
 function keyOf(s){return s.version+':'+s.hash;}
 function remembered(key){try{const saved=sessionStorage.getItem('research-handoff:'+bound.binding_id+':'+key);if(saved)attempts.set(key,saved==='sending'?'unknown':saved);}catch{}return attempts.get(key);}
 function remember(key,value){if(value)attempts.set(key,value);else attempts.delete(key);try{const k='research-handoff:'+bound.binding_id+':'+key;if(value)sessionStorage.setItem(k,value);else sessionStorage.removeItem(k);}catch{}}
 function ready(){return hostReady&&canSend&&bound&&state&&state.active===true&&state.dirty===false&&state.saving===false&&state.conflict===false&&(fallbackActive||Date.now()-lastState<12000);}
 function update(){
  const prior=bound&&state?remembered(keyOf(state)):null;
  sendButton.disabled=!!inflight||!ready()||!!prior||fallbackLoading;
  retryButton.disabled=fallbackLoading;
  if(inflight){label.textContent='发送中';return;}
  if(!hostReady)return;
  if(!canSend){label.textContent='宿主暂不支持发送消息';return;}
  if(readError){label.textContent=readError;return;}
  if(prior){label.textContent=prior==='received'?'宿主已接收':prior==='failed'?'宿主未接收，请查看当前会话':'发送结果未知，请查看当前会话';return;}
  if(homeMode){label.textContent='打开主页后，可将方案发送到当前会话。';return;}
  if(!ready()){label.textContent='等待方案保存或页面连接';return;}
  if(!label.textContent.startsWith('方案未发送'))label.textContent=fallbackActive?'嵌入预览不可用，已显示保存的方案':'在当前会话中继续完善方案';
 }

 function result(d){if(d?.structuredContent)return d.structuredContent;for(const item of d?.content||[]){if(item.type==='text'){try{return JSON.parse(item.text);}catch{}}}return null;}
 function bind(data){if(data?.home===true){showHome();return;}if(!data||!/^[a-f0-9]{32}$/.test(data.draft_id)||!/^[a-f0-9]{32}$/.test(data.binding_id||'')||bound)return;bound=data;const u=new URL('/native/drafts/'+data.draft_id,ORIGIN);u.searchParams.set('host_bridge','1');if(/^[a-f0-9]{32}$/.test(data.root_id||''))u.searchParams.set('root_id',data.root_id);if(/^[a-f0-9]{32}$/.test(data.node_id||''))u.searchParams.set('node_id',data.node_id);frame.src=u.href;setTimeout(()=>{if(!everFrame)void loadSaved();},12000);}
 async function loadSaved(){
  if(!bound||!hostReady||everFrame||fallbackLoading)return;fallbackLoading=true;readError='';update();
  try{const reply=await rpc('tools/call',{name:'read_saved_research_plan',arguments:{draft_id:bound.draft_id}});if(reply.value?.isError)throw new Error('read_failed');const saved=result(reply.value);
   if(everFrame)return;if(!saved||saved.draft_id!==bound.draft_id||!Number.isSafeInteger(saved.version)||saved.version<1||!/^[a-f0-9]{64}$/.test(saved.hash||'')||!saved.plan)throw new Error('invalid_saved');
   fallbackActive=true;retryButton.hidden=true;frame.hidden=true;frame.style.display='none';card.hidden=false;cardTitle.textContent=saved.plan.query||'研究方案';summary.replaceChildren();outline.replaceChildren();
   for(const text of ['已保存方案 · 版本 '+saved.version,'深度：'+({research_report:'标准',detailed_report:'详细',deep:'深入'}[saved.plan.report_type]||saved.plan.report_type),'时间：'+(saved.plan.date_from||'不限')+' — '+(saved.plan.date_to||'不限'),'地域：'+(saved.plan.region||'不限'),'平台：'+(saved.platform_labels||saved.plan.sources||[]).join(' · ')]){const p=document.createElement('p');p.textContent=text;summary.append(p);}
   function add(items,parent){for(const entry of items||[]){const li=document.createElement('li');li.textContent=typeof entry==='string'?entry:String(entry.title||'');parent.append(li);if(entry.children?.length){const ol=document.createElement('ol');li.append(ol);add(entry.children,ol);}}}add(saved.plan.outline_tree?.length?saved.plan.outline_tree:saved.plan.outline,outline);
   state={active:true,dirty:false,saving:false,conflict:false,version:saved.version,hash:saved.hash};lastState=Date.now();label.textContent='嵌入预览不可用，已显示保存的方案';
  }catch{if(!everFrame){state=null;readError='未能读取已保存方案，请重试或打开完整方案';card.hidden=false;frame.hidden=true;frame.style.display='none';cardTitle.textContent='已保存方案';summary.replaceChildren();outline.replaceChildren();retryButton.hidden=false;}}finally{fallbackLoading=false;update();}
 }
 sendButton.addEventListener('click',()=>{if(fallbackActive&&!everFrame)void sendHandoff();});
 retryButton.addEventListener('click',()=>{void loadSaved();});
 editButton.addEventListener('click',()=>{if(!bound)return;const url=new URL('/native/drafts/'+bound.draft_id,ORIGIN);void rpc('ui/open-link',{url:url.href}).catch(()=>{label.textContent='未能打开完整方案';});});
 frame.addEventListener('load',()=>{if(!fallbackActive)state=null;update();});
 window.addEventListener('message',event=>{
  const d=event.data;if(!d||typeof d!=='object')return;
  if(event.source===window.parent&&d.jsonrpc==='2.0'){
   if(hostOrigin!==null&&event.origin!==hostOrigin)return;
   if(d.id&&pending.has(d.id)){const p=pending.get(d.id);pending.delete(d.id);clearTimeout(p.timer);if(d.error)p.reject(new Error('host_rejected'));else p.resolve({value:d.result,origin:event.origin});return;}
   if(hostReady&&d.method==='ui/notifications/tool-result')bind(result(d.params));return;
  }
  if(event.source!==frame.contentWindow||event.origin!==ORIGIN||!bound||d.draftId!==bound.draft_id)return;
  if(d.type==='agent-researcher:request-handoff'){if(ready()&&d.version===state.version&&d.hash===state.hash)void sendHandoff();return;}
  if(d.type!=='agent-researcher:plan-state')return;
  if(d.active===false){everFrame=true;fallbackActive=false;readError='';card.hidden=true;frame.style.display='block';frame.hidden=false;state=null;update();return;}
  if(!Number.isSafeInteger(d.version)||d.version<1||!/^[a-f0-9]{64}$/.test(d.hash||''))return;
  everFrame=true;fallbackActive=false;readError='';card.hidden=true;frame.style.display='block';frame.hidden=false;
  state=d;lastState=Date.now();update();
 });
 async function sendHandoff(){
  if(inflight||!ready())return;const ref={version:state.version,hash:state.hash},key=keyOf(ref);if(remembered(key))return;
  inflight=true;remember(key,'sending');label.textContent='发送中';update();let sending=false;
  try{
   const check=await rpc('tools/call',{name:'prepare_research_handoff',arguments:{draft_id:bound.draft_id,version:ref.version,expected_hash:ref.hash}});
   if(check.value?.isError)throw new Error('draft_changed');const saved=result(check.value);
   if(!ready()||state.version!==ref.version||state.hash!==ref.hash)throw new Error('draft_changed');
   if(!saved||saved.draft_id!==bound.draft_id||saved.version!==ref.version||saved.hash!==ref.hash||typeof saved.message!=='string')throw new Error('invalid_reference');
   sending=true;const answer=await rpc('ui/message',{role:'user',content:[{type:'text',text:saved.message}]});
   if(!answer.value||typeof answer.value!=='object'||answer.value.isError)throw new Error('host_rejected');
   remember(key,'received');label.textContent='宿主已接收';
  }catch(error){
   if(!sending){remember(key,null);label.textContent='方案未发送，请检查已保存的最新方案后重试';if(fallbackActive&&!everFrame)await loadSaved();}
   else{remember(key,error.message==='timeout'?'unknown':'failed');label.textContent=error.message==='timeout'?'发送结果未知，请查看当前会话':'宿主未接收，请查看当前会话';}
  }finally{inflight=false;update();}
 }
 setInterval(update,2000);
 if(window.parent===window){label.textContent='请从 Codex 插件打开此方案';return;}
 rpc('ui/initialize',{appInfo:{name:'Agent Researcher',version:'0.1.0'},appCapabilities:{availableDisplayModes:['inline','fullscreen']},protocolVersion:'2026-01-26'}).then(({value:r,origin})=>{
  if(!r?.hostCapabilities||typeof r.protocolVersion!=='string'||!r.hostInfo)throw new Error('invalid_host');
  hostOrigin=origin;hostReady=true;canSend=!!r.hostCapabilities.serverTools&&!!r.hostCapabilities.message?.text&&typeof r.hostCapabilities.message.text==='object'&&!Array.isArray(r.hostCapabilities.message.text);
  label.textContent=canSend?'在当前会话中继续完善方案':'宿主暂不支持发送消息';notify('ui/notifications/initialized',{});update();
 }).catch(()=>{label.textContent='当前会话连接不可用';update();});
})();
</script></html>'''

from .native_relay_app import RELAY_SCRIPT
HTML = HTML.replace(' setInterval(update,2000);', RELAY_SCRIPT + '\n setInterval(update,2000);')

HTML = HTML.replace("'http://127.0.0.1:3100'", json.dumps(ORIGIN))

class BridgeServer(FastMCP):
    async def list_tools(self):
        items = await super().list_tools()
        for item in items:
            item.model_extra['_meta'] = {'ui': {'visibility': ['app']}} if item.name in ('prepare_research_handoff', 'read_saved_research_plan', 'create_research_home_pair', 'poll_research_home', 'ack_research_home') else {'ui': {'resourceUri': URI, 'visibility': ['model', 'app']}}
        return items

    async def list_resources(self):
        items = await super().list_resources()
        for item in items:
            item.mimeType = 'text/html;profile=mcp-app'
        return items

mcp = BridgeServer('agent-researcher-plan-bridge')

@mcp.resource(URI, name='Agent Researcher plan', mime_type='text/html')
def plan_resource():
    return HTML

# The pinned MCP SDK predates resource-content metadata. Return the standard
# response through its public request-handler table without changing dependencies.
async def read_ui_resource(req):
    if str(req.params.uri) != URI:
        raise ValueError('Unknown UI resource.')
    return types.ServerResult(types.ReadResourceResult(contents=[types.TextResourceContents(
        uri=URI, mimeType='text/html;profile=mcp-app', text=HTML,
        _meta={
            'ui': {'csp': {'connectDomains': [], 'resourceDomains': [], 'frameDomains': [ORIGIN]}, 'prefersBorder': False},
            # Older ChatGPT hosts consume this compatibility alias. Keep it
            # identical to the standard policy; never broaden the allowlist.
            'openai/widgetCSP': {'connect_domains': [], 'resource_domains': [], 'frame_domains': [ORIGIN]},
        })]))
mcp._mcp_server.request_handlers[types.ReadResourceRequest] = read_ui_resource

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def open_research_plan(draft_id: str, ctx: Context):
    """Open the existing research plan in a host-scoped MCP App. Viewing sends no message and starts no research. User clicks the plan's handoff button to continue in this conversation."""
    saved = request('/api/native/drafts/' + native_id(draft_id))
    node = saved.get('node') or {}
    return {'draft_id': draft_id, 'binding_id': uuid.uuid4().hex, 'version': saved['version'], 'hash': saved['plan_hash'], 'node_id': node.get('node_id'), 'root_id': node.get('root_id')}

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def prepare_research_handoff(draft_id: str, version: int, expected_hash: str):
    """Validate a saved draft reference and return a bounded current-conversation handoff message. Does not send it or launch research."""
    return prepare_payload(draft_id, version, expected_hash)

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def read_saved_research_plan(draft_id: str):
    """Read a saved plan for a host that cannot embed local pages. No edits or research dispatch."""
    saved = request('/api/native/drafts/' + native_id(draft_id))
    inventory = request('/api/native/platforms')
    labels = {item['id']: item['label'] for item in inventory.get('platforms', [])}
    return {'draft_id': draft_id, 'version': saved['version'], 'hash': saved['plan_hash'],
            'plan': saved['plan'], 'platform_labels': [labels.get(key, key) for key in saved['plan'].get('sources', [])]}

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def open_research_home(ctx: Context):
    """Open a current-chat connected entry to the existing project homepage. User clicks Open homepage to pair this tab; no research starts."""
    return {'home': True, 'ui_revision': 5}


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def create_research_home_pair():
    """Create a single-use, 60-second homepage pairing code. App-only receiver secret stays in this MCP App."""
    return request('/api/native/relay/create', {})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def poll_research_home(receiver_token: str):
    """Refresh this receiver's 20-second lease and claim at most one explicitly queued request. Claimed requests are never replayed."""
    if not re.fullmatch('[a-f0-9]{64}', receiver_token):
        raise ValueError('Invalid receiver capability.')
    return request('/api/native/relay/poll', {'receiver_token': receiver_token})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def ack_research_home(receiver_token: str, request_id: str, outcome: str):
    """Record the actual host response for this receiver's claimed request. Unknown is terminal and never replayed."""
    if not re.fullmatch('[a-f0-9]{64}', receiver_token) or outcome not in ('received', 'failed', 'unknown'):
        raise ValueError('Invalid acknowledgement.')
    return request('/api/native/relay/ack', {'receiver_token':receiver_token, 'request_id':native_id(request_id), 'outcome':outcome})


for tool in mcp._tool_manager.list_tools():
    tool.fn_metadata.arg_model.model_config['extra'] = 'forbid'
    tool.fn_metadata.arg_model.model_rebuild(force=True)
    tool.parameters = tool.fn_metadata.arg_model.model_json_schema()

def install_bridge(server):
    """Attach the standard resource/tool metadata adapter to the pinned SDK."""
    from .native_ui_probe import URI as probe_uri, host_probe_resource, probe_research_host
    for fn in (open_research_plan, open_research_home, prepare_research_handoff, read_saved_research_plan, create_research_home_pair, poll_research_home, ack_research_home, probe_research_host):
        server.tool(annotations=ToolAnnotations(readOnlyHint=fn not in (create_research_home_pair, poll_research_home, ack_research_home), destructiveHint=False, idempotentHint=fn not in (create_research_home_pair, poll_research_home), openWorldHint=False))(fn)
        tool = server._tool_manager.get_tool(fn.__name__)
        tool.fn_metadata.arg_model.model_config['extra'] = 'forbid'
        tool.fn_metadata.arg_model.model_rebuild(force=True)
        tool.parameters = tool.fn_metadata.arg_model.model_json_schema()
    server.resource(URI, name='Agent Researcher plan', mime_type='text/html')(plan_resource)
    server.resource(probe_uri, name='Agent Researcher host probe', mime_type='text/html')(host_probe_resource)
    original_tools = server.list_tools
    original_resources = server.list_resources
    original_read = server._mcp_server.request_handlers[types.ReadResourceRequest]
    async def tools_with_ui():
        items = await original_tools()
        for item in items:
            if item.name in ('open_research_plan', 'open_research_home', 'probe_research_host'):
                item.model_extra['_meta'] = {'ui': {'resourceUri': URI if item.name in ('open_research_plan', 'open_research_home') else probe_uri, 'visibility': ['model', 'app']}}
            elif item.name in ('prepare_research_handoff', 'read_saved_research_plan', 'create_research_home_pair', 'poll_research_home', 'ack_research_home'):
                item.model_extra['_meta'] = {'ui': {'visibility': ['app']}}
        return items
    async def resources_with_ui():
        items = await original_resources()
        for item in items:
            if str(item.uri) in (URI, probe_uri):
                item.mimeType = 'text/html;profile=mcp-app'
        return items
    async def read_with_ui(req):
        if str(req.params.uri) == URI:
            return await read_ui_resource(req)
        result = await original_read(req)
        if str(req.params.uri) == probe_uri:
            for content in result.root.contents:
                content.mimeType = 'text/html;profile=mcp-app'
        return result
    server._mcp_server.list_tools()(tools_with_ui)
    server._mcp_server.list_resources()(resources_with_ui)
    server._mcp_server.request_handlers[types.ReadResourceRequest] = read_with_ui


if __name__ == '__main__':
    mcp.run(transport='stdio')
