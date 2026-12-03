"""MCP talks to the same running HTTP service/UI, never starts a second worker."""
import json
import re
import os
from urllib.parse import urlsplit, urlencode
from urllib.request import Request, build_opener, ProxyHandler
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from pydantic import StrictInt
from typing import Literal
from .host_discovery import HostDiscovery
from .clarification import CreateDraft, UpdateDraft, StartDraft
from .native_platforms import NativeSource
from .native_depth import ReportType
from .native_images import FetchNativeImage, DiscoverNativeImages
from .native_report_visuals import SaveReportVisuals
from .native_drafts import CreateNativeDraft, AgentUpdateNativeDraft, StartNativeDraft
from .native_research import OutlineNode
from .native_model_routing import LeafModels
from .native_roles import RolePreviewRequest
from .native_projects import CategoryInput, NodeInput, NodeUpdate, RedoInput, ImportInput, SummaryInput, ContinueInput, PromoteDraftInput, ProjectStorageInput
from .native_preview import preview_links

mcp = FastMCP('codex-research-local')
BASE = 'http://127.0.0.1:8765'


def service_base():
    value = os.environ.get('RESEARCH_SERVICE_URL', BASE).rstrip('/')
    parsed = urlsplit(value)
    if parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', 'localhost') or parsed.username or parsed.password or parsed.path or parsed.query or parsed.fragment:
        raise ValueError('Research service must be an HTTP loopback address.')
    return value


def task_path(task_id):
    """Task IDs are opaque lowercase UUID hex, never URL/path fragments."""
    if not isinstance(task_id, str) or re.fullmatch(r'[0-9a-f]{32}', task_id) is None:
        raise ValueError('task_id must be exactly 32 lowercase hexadecimal characters.')
    return '/api/research/' + task_id


def request(path, data=None, timeout=10):
    payload = json.dumps(data).encode() if data is not None else None
    with build_opener(ProxyHandler({})).open(Request(service_base() + path, data=payload, headers={'Content-Type': 'application/json'}), timeout=timeout) as response:
        content = response.read().decode('utf-8')
        result = json.loads(content) if 'application/json' in response.headers.get('Content-Type', '') else content
        return preview_links(result) if path.startswith('/api/native/') else result


def native_id(value):
    if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{32}', value):
        raise ValueError('Expected a 32-character lowercase hexadecimal ID.')
    return value


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def list_native_images(task_id: str):
    """List only saved source-bound image candidates and previous cache attempts; this never downloads images."""
    return request('/api/native/tasks/' + native_id(task_id) + '/images')


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True))
def discover_native_images(task_id: str, discovery: DiscoverNativeImages):
    """After user authorization, refresh image candidates from one exact saved source URL with one bounded GET. No model, retry, image download or report rewrite."""
    return request('/api/native/tasks/' + native_id(task_id) + '/images/discover', discovery.model_dump(), timeout=35)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_native_visuals(task_id: str):
    """Read report-bound visual supplements. This never downloads images or calls a model."""
    return request('/api/native/tasks/' + native_id(task_id) + '/visuals')


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def save_native_visuals(task_id: str, visuals: SaveReportVisuals):
    """Attach explicitly authorized cached images and literal-evidence charts to report headings. No report rewrite, search, model or remote image hotlink."""
    return request('/api/native/tasks/' + native_id(task_id) + '/visuals', visuals.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True))
def fetch_native_image(task_id: str, asset_id: str, fetch: FetchNativeImage):
    """With user authorization covering the selected saved-source image, attempt one bounded public image GET and local raster decode. No model call, redirect or automatic retry."""
    if not re.fullmatch(r'[a-f0-9]{64}', asset_id):
        raise ValueError('Invalid saved asset identity.')
    return request('/api/native/tasks/' + native_id(task_id) + '/images/' + asset_id + '/fetch', fetch.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_native_image(image_request_id: str):
    """Read the saved image request outcome and local content path; cached does not mean visual analysis."""
    return request('/api/native/images/' + native_id(image_request_id))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def cancel_native_image(image_request_id: str):
    """Cancel an image read, preserving unknown remote outcomes and prior cached results."""
    return request('/api/native/images/' + native_id(image_request_id) + '/cancel', {})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_native_platforms():
    """Read the full native platform inventory and implemented scope. This never probes connectivity or claims live availability."""
    return request('/api/native/platforms')


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_native_research_roles():
    """Read available planning roles without changing the saved draft or querying sources."""
    return request('/api/native/research-roles')


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def preview_native_draft_role(draft_id: str, preview: RolePreviewRequest):
    """Read a legacy role preview. Use update_native_draft for explicit conversational role changes and dynamic outlines."""
    return request('/api/native/drafts/' + native_id(draft_id) + '/role-preview', preview.model_dump(exclude_unset=True))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def continue_native_research(task_id: str, continuation: ContinueInput):
    """Prepare a new fixed draft from cancelled/failed/interrupted research and its saved evidence. Does not resume an old worker or replay unknown requests; confirm the new draft to launch a new task."""
    return request('/api/native/tasks/' + native_id(task_id) + '/continue', continuation.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def list_native_projects(q: str = '', category_id: str | None = None, favorites: bool = False, recent: bool = False):
    """Search saved titles/questions across the research tree and return full paths. No research dispatch."""
    return request('/api/native/library?' + urlencode({'q': q, 'category_id': category_id or '', 'favorites': str(favorites).lower(), 'recent': str(recent).lower()}))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def save_native_category(category: CategoryInput, category_id: str | None = None):
    """Create or rename a project category. Counts include root projects only."""
    path = '/api/native/categories' + ('/' + native_id(category_id) + '/update' if category_id else '')
    return request(path, category.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False))
def delete_native_category(category_id: str):
    """Delete only the category; move its root projects to uncategorized and preserve all research, descendants and reports. Missing categories return 404."""
    return request('/api/native/categories/' + native_id(category_id) + '/delete', {})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def create_native_node(node: NodeInput):
    """Save a new root/child and its draft without research dispatch. Open view_url/draft_url for the plan preview and clarify in this Codex conversation; project_url is the separate research map. Confirm the saved version before starting."""
    return request('/api/native/nodes', node.model_dump(exclude_unset=True))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def set_native_project_storage(node_id: str, storage: ProjectStorageInput):
    """Set the user's explicit absolute local folder on a root project, inherited by its children. May create the folder. Future completed reports are saved there; does not move the database or erase old exports."""
    return request('/api/native/nodes/' + native_id(node_id) + '/storage', storage.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def export_native_project_storage(node_id: str):
    """Save completed project reports to its configured local folder. Writes new HTML/Markdown/plan/source snapshots without network requests or overwriting existing files."""
    return request('/api/native/nodes/' + native_id(node_id) + '/storage/export', {})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=True, idempotentHint=False, openWorldHint=False))
def delete_native_project(node_id: str):
    """Remove a root project and its descendants from the library without erasing research data. Active research blocks deletion. Requires explicit user intent to delete the project."""
    return request('/api/native/nodes/' + native_id(node_id) + '/delete', {})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_native_node(node_id: str, tree: bool = False):
    """Read independent reports/versions or the descendant tree; never overwrite a parent report."""
    return request('/api/native/nodes/' + native_id(node_id) + ('/tree' if tree else ''))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def update_native_node(node_id: str, update: NodeUpdate):
    """Rename, favorite or categorize a saved node. Only root projects have a category."""
    return request('/api/native/nodes/' + native_id(node_id) + '/update', update.model_dump(exclude_unset=True))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def redo_native_node(node_id: str, redo: RedoInput):
    """Prepare a new draft for the same question in the same node; does not execute or replace old reports."""
    return request('/api/native/nodes/' + native_id(node_id) + '/drafts', redo.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def import_native_task(node_id: str, task: ImportInput):
    """Explicitly associate one existing unassigned native task. Never infer old task relationships."""
    return request('/api/native/nodes/' + native_id(node_id) + '/import', task.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def prepare_native_summary(node_id: str, summary: SummaryInput):
    """Only on an explicit summary request, save exact descendant report/task/source snapshots as a new draft. This does not generate a report; confirm its context-bound hash to execute."""
    return request('/api/native/nodes/' + native_id(node_id) + '/summaries', summary.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def create_native_draft(draft: CreateNativeDraft):
    """Save a standalone draft only when intentionally outside a project. For normal new research use create_native_node, so the canvas has a research node."""
    return request('/api/native/drafts', draft.model_dump(exclude_unset=True))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def promote_native_draft(draft_id: str, promotion: PromoteDraftInput):
    """Explicitly attach an existing unlaunched standalone draft to a new project root. Preserve its ID, versions, plan and manual choices; no copy or research start. Same request is idempotent."""
    return request('/api/native/drafts/' + native_id(draft_id) + '/project', promotion.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def list_native_drafts():
    """Find recently saved native drafts. Reading never starts research."""
    return request('/api/native/drafts')


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_native_draft(draft_id: str, version: StrictInt | None = None):
    """Read a current draft or immutable historical version; does not dispatch."""
    path = '/api/native/drafts/' + native_id(draft_id)
    if version is not None:
        if version < 1:
            raise ValueError('version must be positive')
        path += '?version=' + str(version)
    return request(path)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def update_native_draft(draft_id: str, update: AgentUpdateNativeDraft):
    """CAS-edit the existing outline. Send the saved version and hash. Use user_requested_role only for an explicit user request to switch roles; preserve the scope and manual choices."""
    return request('/api/native/drafts/' + native_id(draft_id) + '/update', {**update.model_dump(), 'actor': 'agent'})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True))
def start_native_draft(draft_id: str, start: StartNativeDraft):
    """Freeze and execute the exact user-confirmed draft version/hash. Reuse the entire request on uncertain responses; never auto-start restored drafts."""
    return request('/api/native/drafts/' + native_id(draft_id) + '/start', start.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def prepare_native_research(query: str, outline: list[str], sources: list[NativeSource], purpose: str = '', language: Literal['chinese', 'english'] = 'chinese', max_results: int = 3, region: str = '', date_from: str | None = None, date_to: str | None = None, hard_conditions: list[str] = [], exclusions: list[str] = [], report_type: ReportType = 'research_report', max_parallel_agents: int | None = None, outline_tree: list[OutlineNode] | None = None):
    """Save the outline formed in this conversation for user confirmation; does not dispatch models or searches."""
    return request('/api/native/plans', dict(query=query, outline=outline, sources=sources, purpose=purpose, language=language, max_results=max_results, region=region, date_from=date_from, date_to=date_to, hard_conditions=hard_conditions, exclusions=exclusions, report_type=report_type, max_parallel_agents=max_parallel_agents, outline_tree=[node.model_dump() for node in outline_tree] if outline_tree else None))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True))
def start_native_research(plan_id: str, expected_hash: str, model: str, idempotency_key: str, confirmed: bool, provider: Literal['codex', 'api'] = 'codex', leaf_models: LeafModels | None = None):
    """Start a user-confirmed plan. model writes the report. Set leaf_models only with a user-approved pool of discovered Codex IDs for detailed/deep research. Omitting it uses one model throughout."""
    return request('/api/native/plans/' + native_id(plan_id) + '/start', dict(expected_hash=expected_hash, model=model, idempotency_key=idempotency_key, confirmed=confirmed, provider=provider, leaf_models=leaf_models))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def list_native_codex_models():
    """Discover exact model IDs on the research plugin's active Codex connection."""
    return request('/api/codex/status', timeout=25)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_native_research(task_id: str):
    """Read actual native GPTR activity, source content scope and report."""
    return request('/api/native/tasks/' + native_id(task_id))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def cancel_native_research(task_id: str):
    """Stop native research while retaining sources and events."""
    return request('/api/native/tasks/' + native_id(task_id) + '/cancel', {})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True))
def create_research(query: str, hard_conditions: list[str] = [], sources: list[str] = ['bilibili'], max_source_calls: int = 3, source_queries: dict[str, str] = {}, generate_report: bool = False, exclusions: list[str] = [], outline: list[str] = [], local_files: list[str] = [], source_urls: list[str] = [], purpose: str = '', preferences: list[str] = [], region: str = '', language: str = '', date_from: str | None = None, date_to: str | None = None, bilibili_backend: str = 'raw', max_results: int = 2, web_backend: str = 'public', youtube_backend: str = 'official', patents_backend: str = 'serpapi', report_type: str = 'research_report', tone: str = 'Objective', query_domains: list[str] = [], discovery_mode: Literal['plugin_search','selected_urls','host_discovered'] | None = None, host_discovery: HostDiscovery | None = None):
    """Start bounded public metadata research; returns persistent task ID and original UI URL."""
    return request('/api/research', dict(query=query, hard_conditions=hard_conditions, sources=sources, max_source_calls=max_source_calls, source_queries=source_queries, generate_report=generate_report, exclusions=exclusions, outline=outline, local_files=local_files, source_urls=source_urls, purpose=purpose, preferences=preferences, region=region, language=language, date_from=date_from, date_to=date_to, bilibili_backend=bilibili_backend, max_results=max_results, web_backend=web_backend, youtube_backend=youtube_backend, patents_backend=patents_backend, report_type=report_type, tone=tone, query_domains=query_domains, **({'discovery_mode':discovery_mode} if discovery_mode is not None else {}), **({'host_discovery':host_discovery.model_dump()} if host_discovery is not None else {})))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_research(task_id: str):
    """Read task state, source runs, and evidence depth."""
    return request(task_path(task_id))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_results(task_id: str):
    """Read collected results; metadata is not transcript evidence."""
    return get_research(task_id)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def cancel_research(task_id: str):
    """Cancel active work, retaining already collected sources."""
    return request(task_path(task_id) + '/cancel', {})


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True))
def revise_research(task_id: str, hard_conditions: list[str], exclusions: list[str] = [], supplemental_queries: dict[str, str] = {}, additional_source_calls: int = 0, additional_source_urls: list[str] = []):
    """Append conditions while preserving old ones; reuses documents, marks assessment pending."""
    return request(task_path(task_id) + '/revise', dict(hard_conditions=hard_conditions, exclusions=exclusions, supplemental_queries=supplemental_queries, additional_source_calls=additional_source_calls, additional_source_urls=additional_source_urls))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=True))
def resume_research(task_id: str, supplemental_queries: dict[str, str] = {}, additional_source_calls: int = 0, additional_source_urls: list[str] = [], mode: str = 'sources', model_call_limit: int | None = None):
    """Resume stopped work: sources needs new queries/budget; report/assessment require explicit model_call_limit and use saved material, zero source calls; assessment preserves a trusted report. Never auto-replays unknown calls."""
    return request(task_path(task_id) + '/resume', dict(supplemental_queries=supplemental_queries, additional_source_calls=additional_source_calls, mode=mode, model_call_limit=model_call_limit, additional_source_urls=additional_source_urls))


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def list_research():
    """Read up to 100 recent persistent task summaries, without issuing source requests."""
    return request('/api/research')


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def export_results(task_id: str, format: str = 'json'):
    """Export JSON or Markdown."""
    if format not in ('json', 'markdown'):
        raise ValueError('Unsupported format')
    return request(task_path(task_id) + '/export?format=' + format)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_source_status():
    """Read configuration status without exposing secrets."""
    return request('/api/sources')


def draft_path(draft_id):
    # Same opaque ID boundary as tasks: no path/query fragments.
    task_path(draft_id)
    return '/api/clarifications/' + draft_id


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def create_clarification_draft(draft: CreateDraft):
    """Save an offline requirement draft. No source/model/file-content reads; does not start research. Host questions/answers must come from actual conversation, not fabricated user evidence. For arxiv, provide 1-12 concise terms in brief.source_queries.arxiv (each <=40 characters; any term containing Chinese <=12); preserve the full request in query/raw_request. Invalid queries remain needs_input, never truncate."""
    return request('/api/clarifications', draft.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def get_clarification_draft(draft_id: str, version: StrictInt | None = None):
    """Read current or immutable historical card, unresolved questions and version differences. ready is not proof of AI understanding."""
    path = draft_path(draft_id)
    if version is not None:
        if type(version) is not int or version < 1: raise ValueError('Version must be a positive integer')
        path += '?version=' + str(version)
    return request(path)


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False))
def update_clarification_draft(draft_id: str, update: UpdateDraft):
    """Version-checked offline update. Conditions require explicit user-evidenced patches. Nonempty answers default to needs_followup; resolved must reflect actual user intent. Fix execution_validation errors before start: arxiv needs 1-12 concise terms, each <=40 characters, Chinese-containing terms <=12. Keep the original full request and conditions."""
    return request(draft_path(draft_id) + '/update', update.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=True))
def start_confirmed_research(draft_id: str, start: StartDraft):
    """Start the exact authorized card/version/hash under a stable idempotency key. May execute sources/model using its explicit budget. Pure source-query preflight runs before consume; invalid arxiv queries return 422 without launching. Same request retries return one fixed task; interrupted dispatch is never automatically replayed."""
    return request(draft_path(draft_id) + '/start', start.model_dump())


@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def pause_native_research(task_id: str):
    """Pause new dispatch in the same worker; already issued operations may finish."""
    return request('/api/native/tasks/' + native_id(task_id) + '/pause', {})

@mcp.tool(annotations=ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=True, openWorldHint=False))
def resume_native_research(task_id: str):
    """Resume only the same live task; never replay an interrupted worker."""
    return request('/api/native/tasks/' + native_id(task_id) + '/resume', {})


# FastMCP's generated argument models otherwise silently discard unknown keys.
# Keep advertised schemas and runtime validation aligned at all mutation boundaries.
for _name in ('create_research', 'revise_research', 'resume_research', 'pause_native_research', 'resume_native_research',
              'create_clarification_draft', 'update_clarification_draft', 'start_confirmed_research',
              'create_native_draft', 'update_native_draft', 'start_native_draft', 'start_native_research',
              'fetch_native_image', 'continue_native_research', 'save_native_category', 'create_native_node', 'update_native_node', 'redo_native_node', 'import_native_task', 'prepare_native_summary'):
    _tool = mcp._tool_manager.get_tool(_name)
    _args = _tool.fn_metadata.arg_model
    _args.model_config['extra'] = 'forbid'
    _args.model_rebuild(force=True)
    _tool.parameters = _args.model_json_schema()




from .native_handoff_bridge import install_bridge
install_bridge(mcp)


if __name__ == '__main__':
    mcp.run(transport='stdio')
