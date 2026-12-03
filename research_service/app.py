import asyncio
import os
import hashlib
from contextlib import asynccontextmanager
from pathlib import Path
from fastapi import FastAPI, HTTPException, Request, Path as PathParameter
from fastapi.exceptions import RequestValidationError
from fastapi.exception_handlers import request_validation_exception_handler
from typing import Annotated
from fastapi.responses import HTMLResponse, PlainTextResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from .models import ResearchBrief, Revision, Resume
from .host_discovery import markdown_provenance
from .clarification import CreateDraft, UpdateDraft, StartDraft, Conflict, InvalidDraft, InvalidLaunchRecord
from pydantic import ValidationError
from .storage import Store, StaleTaskError
from .service import ResearchService
from .ownership import ServiceOwnership
from .instance_identity import effective_database, instance_identity
from .codex_bridge import connection_status, start_report, CodexError
from .codex_research import CodexResearchRequest, start_research
from .native_research import NativeResearch, NativePlan, NativeStart, NativeConflict
from .native_drafts import NativeDrafts, CreateNativeDraft, UpdateNativeDraft, StartNativeDraft
from .native_projects import NativeProjects, CategoryInput, NodeInput, NodeUpdate, RedoInput, ImportInput, SummaryInput, ContinueInput, PromoteDraftInput, ProjectStorageInput
from .native_chat import NativeChat, ChatRequest, ApplyChat
from .native_report_chat import NativeReportChat, ReportChatRequest
from .native_platforms import platform_status
from .native_dependencies import dependency_status, upstream_snapshot
from .native_images import NativeImages, FetchNativeImage, DiscoverNativeImages
from .native_report_visuals import NativeReportVisuals, SaveReportVisuals
from .native_patent_import import NativePatentImports, AddPatentImport, RemovePatentImport
from .native_patent_routes import PatentPageError
from .source_images import start_image, start_discovery, cache_dir
from .bilibili import SourceError
from fastapi.responses import FileResponse
import re
from pydantic import BaseModel, ConfigDict, Field

ROOT = Path(__file__).resolve().parents[1]
UPSTREAM_SNAPSHOT = upstream_snapshot(ROOT)
BUILD_HASH = hashlib.sha256(b''.join(p.read_bytes() for p in sorted((ROOT / 'research_service').glob('*.py')))).hexdigest()
store = Store(str(effective_database(ROOT)))
INSTANCE_ID = instance_identity(ROOT, store.path)
service = ResearchService(store)
native = NativeResearch(store)
native_drafts = NativeDrafts(native)
native_projects = NativeProjects(native_drafts)
native_chat = NativeChat(native_drafts)
native_report_chat = NativeReportChat(native)
native_images = NativeImages(native)
native.images = native_images
native_visuals = NativeReportVisuals(native, native_images)
native.visuals = native_visuals
native_patent_imports = NativePatentImports(native_drafts)


@asynccontextmanager
async def lifespan(app):
    with ServiceOwnership(store.path):
        service.recover_prepared_launches()
        store.recover()
        native.recover()
        native.platform_connections.recover()
        native_chat.recover()
        native_report_chat.recover()
        native_images.recover()
        native.schedule_douyin_warmup()
        try:
            yield
        finally:
            if native.douyin_warmup is not None:
                native.douyin_warmup.cancel()
                await asyncio.gather(native.douyin_warmup, return_exceptions=True)
            await native.platform_connections.close()
            for turn_id in list(native_report_chat.workers):
                await native_report_chat.cancel(turn_id)
            for image_id in list(native_images.workers):
                await native_images.cancel(image_id)
            for turn_id in list(native_chat.workers):
                await native_chat.cancel(turn_id)
            for task_id in list(service.workers):
                await service.cancel(task_id)
            for task_id in list(native.workers):
                await native.cancel(task_id)


app = FastAPI(title='Codex Research local service', lifespan=lifespan)
from .native_handoff_relay import relay_router
app.include_router(relay_router(native_drafts.get))
from .native_platform_routes import platform_router
from .native_role_routes import create_router as research_role_router
app.include_router(platform_router(native))
app.include_router(research_role_router(native_drafts))
TaskId = Annotated[str, PathParameter(pattern=r'^[0-9a-f]{32}$', min_length=32, max_length=32)]


@app.exception_handler(NativeConflict)
async def native_conflict(request, exc):
    return JSONResponse({'error': str(exc)}, status_code=409)


@app.get('/api/native/tasks/{task_id}/images')
async def native_image_candidates(task_id: TaskId):
    return native_images.list(task_id)


@app.post('/api/native/tasks/{task_id}/images/discover')
async def native_image_discover(task_id: TaskId, body: DiscoverNativeImages):
    return await native_images.discover(task_id, body)


@app.get('/api/native/tasks/{task_id}/visuals')
async def native_visual_list(task_id: TaskId):
    return native_visuals.get(task_id)


@app.post('/api/native/tasks/{task_id}/visuals')
async def native_visual_save(task_id: TaskId, body: SaveReportVisuals):
    return native_visuals.save(task_id, body)


@app.get('/api/native/tasks/{task_id}/visuals/{visual_id}/content')
async def native_visual_content(task_id: TaskId, visual_id: TaskId):
    return Response(native_visuals.content(task_id, visual_id), media_type='image/png', headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})


@app.post('/api/native/tasks/{task_id}/images/{asset_id}/fetch', status_code=202)
async def native_image_fetch(task_id: TaskId, asset_id: Annotated[str, PathParameter(pattern=r'^[a-f0-9]{64}$')], body: FetchNativeImage):
    return native_images.start(task_id, asset_id, body)


@app.get('/api/native/images/{image_id}')
async def native_image_get(image_id: TaskId):
    return native_images.get(image_id)


@app.post('/api/native/images/{image_id}/cancel')
async def native_image_cancel(image_id: TaskId):
    return await native_images.cancel(image_id)


@app.get('/api/native/images/{image_id}/content')
async def native_image_content(image_id: TaskId):
    try:
        content = native_images.content(image_id)
    except KeyError:
        content = native_visuals.content_by_id(image_id)
    return Response(content, media_type='image/png', headers={'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})


@app.get('/api/native/platforms')
async def native_platform_registry():
    return platform_status(connections=native.platform_connections)


@app.get('/api/native/library')
async def native_library(q: str = '', category_id: str | None = None, favorites: bool = False, recent: bool = False):
    return native_projects.library(q, category_id, favorites, recent)


@app.post('/api/native/categories', status_code=201)
async def native_category(body: CategoryInput):
    return native_projects.category(body)


@app.post('/api/native/categories/{category_id}/update')
async def native_category_update(category_id: TaskId, body: CategoryInput):
    return native_projects.category(body, category_id)


@app.post('/api/native/categories/{category_id}/delete')
async def native_category_delete(category_id: TaskId):
    try:
        return native_projects.delete_category(category_id)
    except KeyError:
        return JSONResponse({'error': 'Category not found'}, status_code=404)


@app.post('/api/native/nodes', status_code=201)
async def native_node_create(body: NodeInput):
    return native_projects.create(body)


@app.post('/api/native/nodes/{node_id}/delete')
async def native_node_delete(node_id: TaskId):
    return native_projects.delete(node_id)


@app.post('/api/native/nodes/{node_id}/storage')
async def native_node_storage(node_id: TaskId, body: ProjectStorageInput):
    from .native_project_storage import StorageError
    try:
        return native_projects.storage(node_id, body)
    except StorageError as exc:
        return JSONResponse({'error': str(exc)}, status_code=422)


@app.post('/api/native/nodes/{node_id}/storage/export')
async def native_node_storage_export(node_id: TaskId):
    return native_projects.export_storage(node_id)


@app.get('/api/native/nodes/{node_id}')
async def native_node_get(node_id: TaskId):
    return native_projects.get(node_id)


@app.get('/api/native/nodes/{node_id}/tree')
async def native_node_tree(node_id: TaskId):
    return native_projects.tree(node_id)


@app.post('/api/native/nodes/{node_id}/update')
async def native_node_update(node_id: TaskId, body: NodeUpdate):
    return native_projects.update(node_id, body)


@app.post('/api/native/nodes/{node_id}/open')
async def native_node_open(node_id: TaskId):
    return native_projects.open(node_id)


@app.post('/api/native/nodes/{node_id}/drafts', status_code=201)
async def native_node_redo(node_id: TaskId, body: RedoInput):
    return native_projects.redo(node_id, body)


@app.post('/api/native/nodes/{node_id}/import')
async def native_node_import(node_id: TaskId, body: ImportInput):
    return native_projects.import_task(node_id, body)


@app.post('/api/native/nodes/{node_id}/summaries', status_code=201)
async def native_node_summary(node_id: TaskId, body: SummaryInput):
    return native_projects.summary(node_id, body)


@app.post('/api/native/drafts/{draft_id}/turns', status_code=202)
async def native_chat_create(draft_id: TaskId, body: ChatRequest):
    return native_chat.create(draft_id, body)


@app.get('/api/native/drafts/{draft_id}/turns')
async def native_chat_list(draft_id: TaskId):
    return native_chat.list(draft_id)


@app.get('/api/native/turns/{turn_id}')
async def native_chat_get(turn_id: TaskId):
    return native_chat.get(turn_id)


@app.post('/api/native/turns/{turn_id}/cancel')
async def native_chat_cancel(turn_id: TaskId):
    return await native_chat.cancel(turn_id)


@app.post('/api/native/turns/{turn_id}/apply')
async def native_chat_apply(turn_id: TaskId, body: ApplyChat):
    return native_chat.apply(turn_id, body)


@app.post('/api/native/drafts', status_code=201)
async def native_create_draft(body: CreateNativeDraft):
    return native_drafts.create(body)


@app.post('/api/native/drafts/{draft_id}/project')
async def native_draft_promote(draft_id: TaskId, body: PromoteDraftInput):
    return native_projects.promote_draft(draft_id, body)


@app.get('/api/native/drafts')
async def native_list_drafts():
    return native_drafts.list()


@app.get('/api/native/drafts/{draft_id}')
async def native_get_draft(draft_id: TaskId, version: int | None = None):
    return native_drafts.get(draft_id, version)


@app.post('/api/native/drafts/{draft_id}/update')
async def native_update_draft(draft_id: TaskId, body: UpdateNativeDraft):
    return native_drafts.update(draft_id, body)


@app.post('/api/native/drafts/{draft_id}/start')
async def native_start_draft(draft_id: TaskId, body: StartNativeDraft):
    return await native_drafts.start(draft_id, body)


@app.post('/api/native/plans')
async def native_create_plan(plan: NativePlan):
    return native.create_plan(plan)


@app.get('/api/native/api-status')
async def native_api_status():
    from .native_api import api_status
    return api_status()


@app.get('/api/native/plans/{plan_id}')
async def native_get_plan(plan_id: TaskId):
    return native.get_plan(plan_id)


@app.post('/api/native/plans/{plan_id}/start')
async def native_start_plan(plan_id: TaskId, body: NativeStart):
    return await native.start(plan_id, body)


@app.post('/api/native/tasks/{task_id}/continue', status_code=201)
async def native_continue_task(task_id: TaskId, body: ContinueInput):
    return native_projects.continue_task(task_id, body)


@app.get('/api/native/tasks/{task_id}')
async def native_get_task(task_id: TaskId):
    return native_projects.task_navigation(native.get(task_id))


@app.post('/api/native/tasks/{task_id}/cancel')
async def native_cancel_task(task_id: TaskId):
    return await native.cancel(task_id)


@app.middleware('http')
async def local_only(request: Request, call_next):
    # Prevent browser cross-origin writes / DNS rebinding against the local service.
    host = request.url.hostname
    origin = request.headers.get('origin')
    if host not in ('127.0.0.1', 'localhost', 'testserver'):
        return JSONResponse({'error': 'Local host required'}, status_code=403)
    if origin and origin not in ('http://127.0.0.1:8765', 'http://localhost:8765'):
        return JSONResponse({'error': 'Same origin required'}, status_code=403)
    if request.method == 'POST' and re.fullmatch(r'/api/native/drafts/[^/]+/patent-imports(?:/[^/]+/remove)?', request.url.path):
        maximum = 3_000_000
        length = request.headers.get('content-length')
        if length and (not length.isdigit() or int(length) > maximum):
            return JSONResponse({'error': 'patent_import_request_too_large'}, status_code=413)
        chunks, total = [], 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > maximum:
                return JSONResponse({'error': 'patent_import_request_too_large'}, status_code=413)
            chunks.append(chunk)
        request._body = b''.join(chunks)
    return await call_next(request)


@app.exception_handler(KeyError)
async def missing(request, exc):
    return JSONResponse({'error': 'Task not found'}, status_code=404)


@app.exception_handler(StaleTaskError)
async def stale(request, exc):
    return JSONResponse({'error': 'Task changed; reload before mutation'}, status_code=409)


@app.exception_handler(Conflict)
async def draft_conflict(request, exc):
    return JSONResponse({'error': str(exc)}, status_code=409)


@app.exception_handler(InvalidLaunchRecord)
async def launch_invalid(request, exc):
    return JSONResponse({'error': 'Launch record requires manual review; no dispatch', 'code': exc.code}, status_code=409)


@app.exception_handler(InvalidDraft)
async def draft_invalid(request, exc):
    return JSONResponse({'error': str(exc)}, status_code=422)


@app.exception_handler(ValidationError)
async def draft_schema_invalid(request, exc):
    return JSONResponse({'error': 'Invalid draft schema or final research brief'}, status_code=422)


@app.get('/api/clarification-recovery')
async def clarification_recovery():
    return {'errors': service.clarifications.launch_errors(), 'limit': 100,
            'note': 'Quarantined launch records retained unchanged for manual review; never automatically dispatched or replayed.'}


@app.post('/api/clarifications', status_code=201)
async def create_clarification(draft: CreateDraft):
    saved = service.clarifications.create(draft.model_dump())
    return service.draft_view(saved['draft_id'])


@app.get('/api/clarifications/{draft_id}')
async def get_clarification(draft_id: TaskId, version: int | None = None):
    return service.draft_view(draft_id, version)


@app.post('/api/clarifications/{draft_id}/update')
async def update_clarification(draft_id: TaskId, update: UpdateDraft):
    service.clarifications.update(draft_id, update.model_dump())
    return service.draft_view(draft_id)


@app.post('/api/clarifications/{draft_id}/start', status_code=202)
async def start_clarification(draft_id: TaskId, start: StartDraft):
    return service.start_draft(draft_id, start.model_dump())


@app.get('/health')
async def health():
    return {'status': 'ok', 'mode': 'metadata-default-model-opt-in', 'paid_sources': False, 'build_hash': BUILD_HASH, 'instance_id': INSTANCE_ID, 'ui_build_hash': hashlib.sha256((ROOT / 'research_service/static/research.js').read_bytes()).hexdigest(), **UPSTREAM_SNAPSHOT}


@app.get('/api/codex/status')
async def codex_status():
    return await connection_status()


class CodexReportRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    model: str = Field(min_length=1,max_length=150)
    expected_revision: int = Field(ge=1)
    max_turns: int = Field(ge=1,le=1)


class SourceImageRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    asset_id:str=Field(pattern=r'^[a-f0-9]{64}$')
    expected_revision:int=Field(ge=1)
    additional_source_calls:int=Field(ge=1,le=1)


class ImageDiscoveryRequest(BaseModel):
    model_config=ConfigDict(extra='forbid',strict=True)
    document_id:str=Field(min_length=1,max_length=512)
    expected_revision:int=Field(ge=1)
    additional_source_calls:int=Field(ge=1,le=1)


@app.post('/api/research/{task_id}/images/discover',status_code=202)
async def discover_source_images(task_id:TaskId,body:ImageDiscoveryRequest):
    try:
        return start_discovery(service,task_id,body.document_id,body.expected_revision,body.additional_source_calls)
    except SourceError as exc:
        raise HTTPException(409,exc.message) from None


@app.post('/api/research/{task_id}/images',status_code=202)
async def fetch_source_image(task_id:TaskId,body:SourceImageRequest):
    try:
        return start_image(service,task_id,body.asset_id,body.expected_revision,body.additional_source_calls)
    except SourceError as exc:
        raise HTTPException(409,exc.message) from None


@app.get('/api/research/{task_id}/images/{asset_id}')
async def source_image(task_id:TaskId,asset_id:str):
    if not re.fullmatch(r'[a-f0-9]{64}',asset_id):
        raise HTTPException(404,'Image not found')
    task=store.get(task_id)
    asset=next((a for a in task.get('source_images',[]) if a.get('asset_id')==asset_id and a.get('status')=='cached'),None)
    if not asset or not re.fullmatch(r'[a-f0-9]{64}',asset.get('sha256','')):
        raise HTTPException(404,'Image not cached')
    path=cache_dir(store)/(asset['sha256']+'.png')
    if not path.is_file() or path.stat().st_size>2_000_000 or hashlib.sha256(path.read_bytes()).hexdigest()!=asset['sha256']:
        raise HTTPException(404,'Image cache unavailable')
    return FileResponse(path,media_type='image/png',headers={'X-Content-Type-Options':'nosniff','Cache-Control':'private, max-age=3600'})


@app.post('/api/research/{task_id}/codex-report', status_code=202)
async def codex_report(task_id: TaskId, body: CodexReportRequest):
    try:
        return await start_report(service,task_id,body.model,body.expected_revision,body.max_turns)
    except CodexError as exc:
        raise HTTPException(409,str(exc)) from None


@app.post('/api/codex/research', status_code=202)
async def codex_research(body: CodexResearchRequest):
    try:
        return await start_research(service,body)
    except CodexError as exc:
        raise HTTPException(409,str(exc)) from None


@app.post('/api/research', status_code=202)
async def create_research(brief: ResearchBrief):
    task = service.create(brief)
    return {**task, 'view_url': f"http://127.0.0.1:8765/?task_id={task['task_id']}"}


@app.get('/api/research')
async def list_research():
    return {'tasks': store.list_tasks(), 'limit': 100}


@app.get('/api/research/{task_id}')
async def get_research(task_id: TaskId):
    return store.get(task_id)


@app.post('/api/research/{task_id}/cancel')
async def cancel_research(task_id: TaskId):
    return await service.cancel(task_id)


@app.post('/api/research/{task_id}/revise')
async def revise_research(task_id: TaskId, revision: Revision):
    try:
        return service.revise(task_id, revision)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@app.post('/api/research/{task_id}/resume')
async def resume_research(task_id: TaskId, resume: Resume):
    try:
        return service.resume(task_id, resume)
    except ValueError as exc:
        raise HTTPException(409, str(exc)) from None


@app.get('/api/research/{task_id}/export')
async def export_results(task_id: TaskId, format: str = 'json'):
    task = store.get(task_id)
    if format == 'json':
        return task
    if format == 'markdown':
        return PlainTextResponse(task['report'] + markdown_provenance(task), media_type='text/markdown')
    raise HTTPException(422, 'Supported formats: json, markdown')


@app.get('/api/sources')
async def get_source_status():
    import shutil
    signer = os.environ.get('BILIBILI_RAW_PYTHON')
    return {'source_images': {'version':1,'discover':True,'fetch':True}, 'bilibili': {'status': 'unverified' if signer and Path(signer).is_file() else 'unconfigured', 'backend_version': 'bilibili-public-raw-v1', 'default_backend': 'raw', 'capabilities': ['prepare_search', 'search', 'fetch'], 'read_depth': 'metadata/description', 'paid': False,
                         'legacy_cli': {'available': bool(shutil.which('bili')), 'request_accounting': 'command operations only; internal HTTP count unknown'},
                         'note': 'Raw search requires explicit pinned signer; no automatic legacy fallback. Detail and search have separate validation evidence.'},
            'arxiv': {'status': 'unverified', 'backend_version': 'arxiv-atom-v1', 'capabilities': ['search', 'fetch'], 'read_depth': 'abstract', 'paid': False},
            'youtube': service.youtube_status(),
            'patents': service.patents_status(),
            'local': {'status': 'unverified' if os.environ.get('RESEARCH_LOCAL_ROOTS') else 'unconfigured', 'paid': False, 'capabilities': ['selected_files'], 'formats': ['txt', 'md', 'pdf_text_layer']},
            'web': {**service.web.configuration_status(), 'additional_source_urls': True, 'host_discovery': {'schema_version':1, 'new_tasks_only':True, 'trust':'client_declared_not_authenticated'}, 'tavily': service.tavily.configuration_status()},
            'x': service.x_status()}


@app.get('/api/quota')
async def get_quota_status():
    return {'reservations': store.quota_status(), 'note': 'Conservative local reservations, not a provider balance assertion.'}


frontend = ROOT / 'upstream/frontend'
if frontend.exists():
    app.mount('/site', StaticFiles(directory=frontend), name='upstream-frontend')
    app.mount('/static', StaticFiles(directory=frontend / 'static'), name='upstream-static')
app.mount('/extension', StaticFiles(directory=ROOT / 'research_service/static'), name='extension')


@app.get('/', response_class=HTMLResponse)
async def index():
    if not (frontend / 'index.html').exists():
        raise HTTPException(503, 'Pinned official upstream checkout required')
    original = (frontend / 'index.html').read_text(encoding='utf-8')
    return original.replace('</body>', '<script src="/extension/research.js"></script></body>')


@app.get('/api/native/dependencies')
def native_dependency_status():
    return dependency_status()


@app.post('/api/native/tasks/{task_id}/report-turns', status_code=202)
async def native_report_chat_create(task_id: TaskId, body: ReportChatRequest):
    return native_report_chat.create(task_id, body)

@app.get('/api/native/tasks/{task_id}/report-turns')
async def native_report_chat_list(task_id: TaskId):
    return native_report_chat.list(task_id)

@app.get('/api/native/report-turns/{turn_id}')
async def native_report_chat_get(turn_id: TaskId):
    return native_report_chat.get(turn_id)

@app.post('/api/native/report-turns/{turn_id}/cancel')
async def native_report_chat_cancel(turn_id: TaskId):
    return await native_report_chat.cancel(turn_id)


@app.post('/api/native/tasks/{task_id}/pause')
async def native_task_pause(task_id: TaskId):
    return native.pause(task_id)

@app.post('/api/native/tasks/{task_id}/resume')
async def native_task_resume(task_id: TaskId):
    return native.resume(task_id)


class NativePDFRequest(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_report_hash: str = Field(pattern=r'^[a-f0-9]{64}$')

@app.post('/api/native/tasks/{task_id}/pdf')
async def native_task_pdf(task_id: TaskId, body: NativePDFRequest):
    from .native_pdf_export import report_hash, PDFExportError
    from .native_pdf_runner import render_saved_pdf
    task = native.get(task_id)
    report = task.get('report', '')
    if task.get('visual_completion_pending'):
        raise HTTPException(409, 'Report visuals are still being prepared.')
    if not report.strip():
        raise HTTPException(409, 'A saved report is required.')
    if report_hash(report) != body.expected_report_hash:
        raise NativeConflict('Report changed; reload before exporting.')
    images, total_bytes, seen = [], 0, set()
    known_urls = {url for source in task['sources'] for url in [source['url'], *(source.get('aliases') or []), source.get('representative_url')] if isinstance(url,str)}
    image_state = native_images.list(task_id)
    current_candidates = {candidate['asset_id']: candidate for candidate in image_state['candidates']}
    for record in image_state['requests']:
        candidate = record.get('candidate') or {}
        current_candidate = current_candidates.get(record.get('asset_id'))
        if not current_candidate or any(candidate.get(key) != current_candidate.get(key) for key in ('asset_id', 'url', 'source_url', 'document_id')):
            continue
        if record.get('status') != 'cached' or record.get('origin') == 'report_automatic' or candidate.get('source_url') not in known_urls or record.get('asset_id') in seen:
            continue
        try:
            data = native_images.content(record['image_request_id'])
        except KeyError:
            continue
        if len(data) > 2_000_000 or total_bytes + len(data) > 16_000_000:
            continue
        images.append({'data': data, 'source_url': candidate['source_url'], 'caption': candidate.get('caption') or candidate.get('alt') or candidate.get('title') or ''})
        total_bytes += len(data)
        seen.add(record.get('asset_id'))
        if len(images) == 12:
            break
    try:
        visuals = native_visuals.bundle(task_id)
        if visuals:
            images = []  # An explicit visual edition selects its figures; do not append a second cache gallery.
        data = await render_saved_pdf(report, task['plan']['query'], task['sources'], images, visuals=visuals,
                                      language=task['plan'].get('language', 'chinese'), report_type=task['plan'].get('report_type', 'research_report'))
    except PDFExportError as exc:
        raise HTTPException(422, str(exc)) from None
    return Response(data, media_type='application/pdf', headers={'Content-Disposition': f'attachment; filename="research-{task_id}.pdf"',
                    'ETag': '"' + body.expected_report_hash + '"', 'X-Content-Type-Options': 'nosniff', 'Cache-Control': 'no-store'})


@app.exception_handler(PatentPageError)
async def native_patent_parse_error(request, exc):
    return JSONResponse({'error': exc.code}, status_code=422)

@app.post('/api/native/drafts/{draft_id}/patent-imports', status_code=201)
async def native_patent_material_add(draft_id: TaskId, body: AddPatentImport):
    return native_patent_imports.add(draft_id, body)

@app.post('/api/native/drafts/{draft_id}/patent-imports/{import_id}/remove')
async def native_patent_material_remove(draft_id: TaskId, import_id: TaskId, body: RemovePatentImport):
    return native_patent_imports.remove(draft_id, import_id, body)


@app.exception_handler(RequestValidationError)
async def safe_native_upload_validation(request: Request, exc):
    if re.fullmatch(r'/api/native/drafts/[^/]+/patent-imports(?:/[^/]+/remove)?', request.url.path):
        return JSONResponse({'error': 'invalid_patent_import_request'}, status_code=422)
    return await request_validation_exception_handler(request, exc)
