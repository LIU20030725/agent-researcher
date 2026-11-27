"""Standalone read-only MCP Apps handshake probe; no messages or research dispatch."""
from mcp.server.fastmcp import FastMCP, Context
from mcp.types import ToolAnnotations

URI = 'ui://agent-researcher/host-probe'
HTML = '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Agent Researcher 连接检查</title><style>body{background:#f6f1e5;color:#29251e;font:15px/1.6 system-ui;padding:20px}pre{white-space:pre-wrap}h2{font-family:serif;font-weight:500}</style><h2>Agent Researcher 连接检查</h2><p id="status">正在检查宿主连接</p><pre id="result"></pre><script>
(()=>{'use strict';
const status=document.getElementById('status'),output=document.getElementById('result');
const id='research-probe-'+crypto.randomUUID();let finished=false;
const timer=setTimeout(()=>{if(!finished){finished=true;status.textContent='未建立 MCP Apps 宿主连接';output.textContent='没有发送消息，也没有启动调研。';}},8000);
window.addEventListener('message',event=>{
 if(event.source!==window.parent||finished||!event.data||event.data.jsonrpc!=='2.0'||event.data.id!==id)return;
 const data=event.data;finished=true;clearTimeout(timer);
 if(data.error||!data.result||typeof data.result.protocolVersion!=='string'||!data.result.hostCapabilities||!data.result.hostInfo){status.textContent='宿主握手失败';return;}
 const r=data.result;
 window.parent.postMessage({jsonrpc:'2.0',method:'ui/notifications/initialized',params:{}},'*');
 status.textContent='宿主握手成功（尚未发送消息）';
 output.textContent=JSON.stringify({protocolVersion:r.protocolVersion,host:r.hostInfo.name,messageCapability:r.hostCapabilities.message??null,serverTools:Boolean(r.hostCapabilities.serverTools),frameDomains:r.hostCapabilities.sandbox?.csp?.frameDomains??[],messageSent:false},null,2);
});
if(window.parent===window){finished=true;clearTimeout(timer);status.textContent='此页面未在 MCP Apps 宿主中打开';return;}
window.parent.postMessage({jsonrpc:'2.0',id,method:'ui/initialize',params:{appInfo:{name:'Agent Researcher Probe',version:'0.1.0'},appCapabilities:{availableDisplayModes:['inline']},protocolVersion:'2026-01-26'}},'*');
})();
</script></html>'''

class ProbeServer(FastMCP):
    async def list_resources(self):
        resources = await super().list_resources()
        for resource in resources:
            if str(resource.uri) == URI:
                resource.mimeType = 'text/html;profile=mcp-app'
        return resources

    async def read_resource(self, uri):
        resources = await super().read_resource(uri)
        for resource in resources:
            if str(uri) == URI:
                resource.mime_type = 'text/html;profile=mcp-app'
        return resources

    async def list_tools(self):
        tools = await super().list_tools()
        for tool in tools:
            if tool.name == 'probe_research_host':
                tool.model_extra['_meta'] = {'ui': {'resourceUri': URI, 'visibility': ['model', 'app']}}
        return tools

mcp = ProbeServer('agent-researcher-host-probe')

@mcp.resource(URI, name='Agent Researcher host handshake', mime_type='text/html')
def host_probe_resource():
    return HTML

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def probe_research_host(ctx: Context):
    """Open a read-only MCP Apps handshake probe. Never sends chat messages, opens another thread, or starts research."""
    capabilities = ctx.session.client_params.capabilities.model_dump(by_alias=True, exclude_none=True)
    return {'ui_resource': URI, 'client_ui_extension': capabilities.get('extensions', {}).get('io.modelcontextprotocol/ui'), 'message_sent': False, 'research_started': False}

if __name__ == '__main__':
    mcp.run(transport='stdio')
