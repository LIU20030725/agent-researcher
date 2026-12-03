"""Serve the shared research interface as a host-connected MCP App."""

from pathlib import Path
import re
from typing import Literal
from urllib.parse import urlencode
import uuid

from mcp import types
from mcp.server.fastmcp import Context, FastMCP
from mcp.types import ToolAnnotations

from .native_ui_api import ui_request


URI = 'ui://agent-researcher/research-app-v6'
APP_FILE = Path(__file__).resolve().parents[1] / 'frontend' / 'mcp-app' / 'dist' / 'index.html'
APP_ONLY = frozenset((
    'prepare_research_handoff', 'read_saved_research_plan', 'research_ui_request', 'research_ui_read',
    'create_research_home_pair', 'poll_research_home', 'ack_research_home',
))
MUTATING = frozenset(('research_ui_request', 'create_research_home_pair', 'poll_research_home', 'ack_research_home'))


def native_id(value):
    if not isinstance(value, str) or not re.fullmatch('[a-f0-9]{32}', value):
        raise ValueError('Invalid draft id.')
    return value


def request(path, data=None):
    from .mcp_server import request as service_request
    return service_request(path, data)


def prepare_payload(draft_id, version, expected_hash):
    native_id(draft_id)
    if type(version) is not int or version < 1 or not isinstance(expected_hash, str) or not re.fullmatch('[a-f0-9]{64}', expected_hash):
        raise ValueError('Invalid saved draft reference.')
    saved = request('/api/native/drafts/' + draft_id)
    if saved['version'] != version or saved['plan_hash'] != expected_hash:
        raise ValueError('Draft changed; reload the saved plan before sending.')
    message = (
        '请在当前会话继续完善这份研究方案。先读取最新持久化草稿，按题目和所选角色拟定或调整提纲。'
        '角色影响重点，研究范围以用户要求为准。保留用户已确认的条目和手选的平台、深度、时间、地域。'
        '信息够用就给出提纲，只有关键歧义才提问。版本变更时重新核对，不启动调研。\n'
        + '草稿：' + draft_id + '\n版本：' + str(version)
        + '\n方案 hash：' + expected_hash + '\n研究问题：' + str(saved['plan']['query'])
    )
    return {'draft_id': draft_id, 'version': version, 'hash': expected_hash, 'message': message}


def plan_resource():
    if not APP_FILE.is_file():
        raise RuntimeError('Research MCP App has not been built. Run the MCP App frontend build before opening it.')
    return APP_FILE.read_bytes().decode('utf-8')


def annotations(name):
    return ToolAnnotations(
        readOnlyHint=name not in MUTATING,
        destructiveHint=name == 'research_ui_request',
        idempotentHint=name not in ('research_ui_request', 'create_research_home_pair', 'poll_research_home'),
        openWorldHint=name == 'research_ui_request',
    )


def apply_tool_metadata(items, probe_uri=None):
    for item in items:
        if item.name in APP_ONLY:
            item.model_extra['_meta'] = {'ui': {'visibility': ['app']}}
        elif item.name in ('open_research_home', 'open_research_plan'):
            item.model_extra['_meta'] = {'ui': {'resourceUri': URI, 'visibility': ['model', 'app']}}
        elif item.name == 'probe_research_host' and probe_uri:
            item.model_extra['_meta'] = {'ui': {'resourceUri': probe_uri, 'visibility': ['model', 'app']}}
    return items


class BridgeServer(FastMCP):
    async def list_tools(self):
        return apply_tool_metadata(await super().list_tools())

    async def list_resources(self):
        items = await super().list_resources()
        for item in items:
            if str(item.uri) == URI:
                item.mimeType = 'text/html;profile=mcp-app'
        return items


mcp = BridgeServer('agent-researcher-app')
mcp.resource(URI, name='Agent Researcher', mime_type='text/html')(plan_resource)


async def read_ui_resource(req):
    if str(req.params.uri) != URI:
        raise ValueError('Unknown UI resource.')
    return types.ServerResult(types.ReadResourceResult(contents=[types.TextResourceContents(
        uri=URI, mimeType='text/html;profile=mcp-app', text=plan_resource(),
        _meta={
            'ui': {'csp': {'connectDomains': [], 'resourceDomains': [], 'frameDomains': []}, 'prefersBorder': False},
            'openai/widgetCSP': {'connect_domains': [], 'resource_domains': [], 'frame_domains': []},
        },
    )]))


mcp._mcp_server.request_handlers[types.ReadResourceRequest] = read_ui_resource


def open_research_plan(draft_id: str, ctx: Context):
    """Open the saved plan inside the current-chat research MCP App. Viewing starts no research."""
    saved = request('/api/native/drafts/' + native_id(draft_id))
    node = saved.get('node') or {}
    query = {key: node[key] for key in ('root_id', 'node_id') if node.get(key)}
    route = '/native/drafts/' + draft_id + ('?' + urlencode(query) if query else '')
    return {'draft_id': draft_id, 'binding_id': uuid.uuid4().hex, 'version': saved['version'],
            'hash': saved['plan_hash'], 'node_id': node.get('node_id'), 'root_id': node.get('root_id'),
            'route': route, 'ui_revision': 6}


def open_research_home(ctx: Context):
    """Open the actual project homepage inside a current-chat connected MCP App. Viewing starts no research."""
    return {'home': True, 'route': '/native/projects', 'binding_id': uuid.uuid4().hex, 'ui_revision': 6}


def prepare_research_handoff(draft_id: str, version: int, expected_hash: str):
    """Validate a saved plan version before its View sends a message to its own host conversation."""
    return prepare_payload(draft_id, version, expected_hash)


def read_saved_research_plan(draft_id: str):
    """Read the existing saved plan and platform labels without dispatching research."""
    saved = request('/api/native/drafts/' + native_id(draft_id))
    inventory = request('/api/native/platforms')
    labels = {item['id']: item['label'] for item in inventory.get('platforms', [])}
    return {'draft_id': draft_id, 'version': saved['version'], 'hash': saved['plan_hash'],
            'plan': saved['plan'], 'platform_labels': [labels.get(key, key) for key in saved['plan'].get('sources', [])]}


def research_ui_request(method: Literal['GET', 'POST'], path: str, body: dict | None = None):
    """Call one allowlisted local research API from the MCP App. Only an explicit UI action may invoke a write."""
    return ui_request(method, path, body)


def research_ui_read(path: str):
    """Read one allowlisted local research API for the current App view, without dispatching work."""
    return ui_request('GET', path)


# Compatibility for already-open v5 cards. The v6 application never uses this relay.
def create_research_home_pair():
    """Create a pairing code for an already-open legacy v5 card."""
    return request('/api/native/relay/create', {})


def poll_research_home(receiver_token: str):
    """Poll an already-open legacy card's scoped queue."""
    if not re.fullmatch('[a-f0-9]{64}', receiver_token):
        raise ValueError('Invalid receiver capability.')
    return request('/api/native/relay/poll', {'receiver_token': receiver_token})


def ack_research_home(receiver_token: str, request_id: str, outcome: str):
    """Acknowledge an already-open legacy card's host result."""
    if not re.fullmatch('[a-f0-9]{64}', receiver_token) or outcome not in ('received', 'failed', 'unknown'):
        raise ValueError('Invalid acknowledgement.')
    return request('/api/native/relay/ack', {'receiver_token': receiver_token, 'request_id': native_id(request_id), 'outcome': outcome})


TOOLS = (open_research_home, open_research_plan, prepare_research_handoff, read_saved_research_plan,
         research_ui_read, research_ui_request, create_research_home_pair, poll_research_home, ack_research_home)


def register_tools(server, functions):
    for fn in functions:
        server.tool(annotations=annotations(fn.__name__))(fn)
        tool = server._tool_manager.get_tool(fn.__name__)
        tool.fn_metadata.arg_model.model_config['extra'] = 'forbid'
        tool.fn_metadata.arg_model.model_rebuild(force=True)
        tool.parameters = tool.fn_metadata.arg_model.model_json_schema()


register_tools(mcp, TOOLS)


def install_bridge(server):
    """Attach host UI resources and app-only API transport to the existing MCP server."""
    from .native_ui_probe import URI as probe_uri, host_probe_resource, probe_research_host

    register_tools(server, TOOLS + (probe_research_host,))
    server.resource(URI, name='Agent Researcher', mime_type='text/html')(plan_resource)
    server.resource(probe_uri, name='Agent Researcher host probe', mime_type='text/html')(host_probe_resource)
    original_tools = server.list_tools
    original_resources = server.list_resources
    original_read = server._mcp_server.request_handlers[types.ReadResourceRequest]

    async def tools_with_ui():
        return apply_tool_metadata(await original_tools(), probe_uri)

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
