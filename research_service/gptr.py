"""Isolated pinned GPTR integration, enabled only by explicit local model config."""
import asyncio
from .evidence_windows import select_model_evidence
import json
import os
import hashlib
import hmac
import secrets
from pathlib import Path
import sys
from urllib.parse import urlsplit
from .bilibili import SourceError
from .source_selection import filter_payload
from .domains import matches_domains
from .source_associations import build_associations, POLICY as ASSOCIATION_POLICY

LEDGERS = Path(__file__).resolve().parents[1] / 'state/model-ledgers'
MAX_CHECKPOINT_BYTES = 2_000_000


def read_report_checkpoint(task):
    """Recover only this task revision's atomically saved report, not completion."""
    path = ledger_path(task).with_suffix('.report.json')
    try:
        if path.stat().st_size > MAX_CHECKPOINT_BYTES:
            return None
        with path.open('rb') as stream:
            raw = stream.read(MAX_CHECKPOINT_BYTES + 1)
        if len(raw) > MAX_CHECKPOINT_BYTES:
            return None
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result:
                    raise ValueError('Duplicate checkpoint key')
                result[key] = value
            return result
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
        if (not isinstance(value, dict) or set(value) != {'schema_version', 'report', 'assessment_complete'}
                or type(value['schema_version']) is not int or value['schema_version'] != 1
                or value['assessment_complete'] is not False or not isinstance(value['report'], str)
                or not value['report'].strip()):
            return None
        return value
    except (OSError, ValueError, UnicodeError):
        return None


def read_draft_checkpoint(task):
    """Draft is display-only, never an authorized complete report or resume node."""
    from .detailed import source_hash
    path = ledger_path(task).with_suffix('.draft.json')
    try:
        with path.open('rb') as stream:
            raw = stream.read(MAX_CHECKPOINT_BYTES + 1)
        if len(raw) > MAX_CHECKPOINT_BYTES:
            return None
        def unique(pairs):
            result = {}
            for key, value in pairs:
                if key in result: raise ValueError('Duplicate draft key')
                result[key] = value
            return result
        value = json.loads(raw.decode('utf-8'), object_pairs_hook=unique)
        if isinstance(value, dict) and value.get('report_type') == 'deep':
            from .deep import validate_deep_draft
            return validate_deep_draft(value, task, filter_payload(safe_source_payload(task)), read_ledger(task))
        if (not isinstance(value, dict) or type(value.get('schema_version')) is not int or value.get('schema_version') != 1
                or value.get('task_id') != task['task_id'] or type(value.get('revision_id')) is not int or value.get('revision_id') != task['revision_id']
                or value.get('report_type') != 'detailed_report' or task['brief'].get('report_type') != 'detailed_report'
                or type(value.get('max_subtopics')) is not int or value.get('max_subtopics') != 1 or value.get('complete_report') is not False
                or value.get('resumable') is not False or not isinstance(value.get('drafts'), list)
                or value.get('source_hash') != source_hash(filter_payload(safe_source_payload(task)))):
            return None
        stages = {'planning', 'subtopics', 'introduction', 'section_headers', 'chapter', 'conclusion'}
        drafts = value['drafts']
        if len(drafts) > 3 or any(not isinstance(d, dict) or set(d) != {'stage', 'text'} or d['stage'] not in {'introduction','chapter','conclusion'} or not isinstance(d['text'], str) or not d['text'].strip() or len(d['text']) > MAX_CHECKPOINT_BYTES for d in drafts):
            return None
        if len({d['stage'] for d in drafts}) != len(drafts):
            return None
        completed = value.get('completed_stages')
        if not isinstance(completed, list) or not 1 <= len(completed) <= 7 or value.get('stage') not in stages:
            return None
        for stage in completed:
            if not isinstance(stage, dict) or set(stage) != {'stage_id','node_id','parent_id'} or stage['stage_id'] not in stages or stage['node_id'] not in ('root','subtopic-1') or stage['parent_id'] != (None if stage['node_id']=='root' else 'root'):
                return None
        expected = [('planning','root'),('subtopics','root'),('introduction','root'),('planning','subtopic-1'),('section_headers','subtopic-1'),('chapter','subtopic-1'),('conclusion','root')]
        if [(r['stage_id'],r['node_id']) for r in completed] != expected[:len(completed)] or value['stage'] != completed[-1]['stage_id']:
            return None
        if [d['stage'] for d in drafts] != [r['stage_id'] for r in completed if r['stage_id'] in ('introduction','chapter','conclusion')]:
            return None
        indices = value.get('ledger_indices')
        if not isinstance(indices, list) or len(indices)>10 or any(type(i) is not int or not 0<=i<10 for i in indices) or indices != list(range(len(indices))):
            return None
        return value
    except (OSError, ValueError, TypeError, KeyError):
        return None


def ledger_path(task):
    import re
    if not re.fullmatch(r'[a-f0-9]{32}', task['task_id']):
        raise ValueError('Invalid task identifier')
    return LEDGERS / f"{task['task_id']}-{int(task['revision_id'])}.jsonl"


def read_ledger(task):
    path = ledger_path(task)
    records = {}
    if path.exists():
        for line in path.read_text(encoding='utf-8').splitlines():
            try:
                item = json.loads(line)
                records[item['index']] = item
            except (ValueError, KeyError):
                continue  # A truncated final line cannot erase earlier unknown reservations.
    return list(records.values())


def model_config():
    path = os.environ.get('RESEARCH_MODEL_CONFIG')
    if not path:
        raise SourceError('unconfigured', 'Set an explicitly authorized RESEARCH_MODEL_CONFIG file before model research.')
    try:
        data = json.loads(Path(path).read_text(encoding='utf-8-sig'))
        required = ('base_url', 'model', 'api_key_env', 'max_model_calls', 'max_output_tokens', 'max_total_input_bytes')
        if not isinstance(data, dict) or any(k not in data for k in required):
            raise ValueError()
        url = urlsplit(data['base_url'])
        if url.scheme != 'https' or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError()
        if not isinstance(data['model'], str) or not data['model'].strip():
            raise ValueError()
        for key, maximum in [('max_model_calls', 10), ('max_output_tokens', 8192), ('max_total_input_bytes', 500000)]:
            if type(data[key]) is not int or not 1 <= data[key] <= maximum:
                raise ValueError()
        secret = os.environ.get(data['api_key_env'])
        if not secret:
            raise SourceError('unconfigured', 'Explicit model key environment variable is not configured.')
    except SourceError:
        raise
    except Exception:
        raise SourceError('unconfigured', 'Invalid explicit model configuration; values withheld.') from None
    return {k: data[k] for k in required}, secret


def assessment_resume_report(task, prior_task):
    """Service-only: prior_task must come from persisted storage, never request JSON.

    No caller-supplied filename is opened. A successful stored report is a trusted
    service record, not cryptographic proof; the API owner must load it itself.
    """
    try:
        ledger_path(task)
        ledger_path(prior_task)
        if (task['task_id'] != prior_task['task_id'] or
                type(task['revision_id']) is not int or type(prior_task['revision_id']) is not int or
                not 0 <= prior_task['revision_id'] < task['revision_id']):
            raise ValueError()
        checkpoint = read_report_checkpoint(prior_task)
        if checkpoint:
            report, origin = checkpoint['report'], 'revision_checkpoint'
        elif prior_task.get('model_run', {}).get('status') == 'success':
            report, origin = prior_task.get('report'), 'persisted_successful_report'
        else:
            raise ValueError()
        if not isinstance(report, str) or not report.strip():
            raise ValueError()
        envelope = dict(schema_version=1, report=report, origin=origin,
                        task_id=task['task_id'], source_revision=prior_task['revision_id'], revision_id=task['revision_id'])
        if len(json.dumps(envelope, ensure_ascii=False).encode('utf-8')) > MAX_CHECKPOINT_BYTES:
            raise ValueError()
        return envelope
    except (ValueError, TypeError, KeyError, AttributeError):
        raise SourceError('failed', 'Assessment-only resume requires a trusted earlier report for the same task.') from None


def report_authorization(envelope, ledger, secret):
    """Bind internal IPC report text to this invocation, revision and output journal."""
    message = json.dumps(dict(report=envelope, ledger=str(ledger)), ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')
    return hmac.new(secret.encode('ascii'), message, hashlib.sha256).hexdigest()


async def synthesize(task, configured=None, *, assessment_only=False, prior_task=None):
    resume_report = assessment_resume_report(task, prior_task) if assessment_only else None
    config, key = configured or model_config()
    path = ledger_path(task)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() or path.with_suffix('.report.json').exists() or path.with_suffix('.draft.json').exists():
        raise SourceError('failed', 'Existing model dispatch journal requires review; refusing automatic repeated spend.')
    env = {k: v for k, v in os.environ.items() if k.upper() in ('PATH', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'HTTP_PROXY', 'HTTPS_PROXY', 'ALL_PROXY', 'NO_PROXY')}
    env.update(PYTHONIOENCODING='utf-8', PYTHONUTF8='1', RESEARCH_WORKER_KEY=key)
    payload_data = safe_source_payload(task)
    payload_data.update(model=config, ledger_path=str(path), source_task_id=task['task_id'], source_revision_id=task['revision_id'])
    if assessment_only:
        secret = secrets.token_hex(32)
        env['RESEARCH_REPORT_AUTH'] = secret
        payload_data.update(mode='assessment_only', trusted_report=resume_report,
                            report_authorization=report_authorization(resume_report, path, secret))
    payload = json.dumps(payload_data, ensure_ascii=False).encode('utf-8')
    process = await asyncio.create_subprocess_exec(sys.executable, '-m', 'research_service.gptr_worker', stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
    try:
        stdout, _ = await asyncio.wait_for(process.communicate(payload), timeout=240)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
        if process.returncode is None:
            process.kill()
        await process.communicate()
        if isinstance(exc, asyncio.CancelledError):
            raise
        raise SourceError('network_error', 'Model worker timed out; dispatched outcome unknown. No automatic retry.') from None
    try:
        result = json.loads(stdout.decode('utf-8'))
    except (ValueError, UnicodeError):
        raise SourceError('failed', 'GPTR worker failed; diagnostics withheld.') from None
    if not isinstance(result, dict):
        raise SourceError('failed', 'Invalid GPTR worker result.')
    result.setdefault('source_selection', payload_data['source_selection'])
    return result


def safe_source_payload(task):
    """Explicit model-facing fields; local file locations and provider raw omitted."""
    brief = {k: v for k, v in task['brief'].items() if k in (
        'query', 'hard_conditions', 'exclusions', 'purpose', 'preferences', 'region',
        'language', 'date_from', 'date_to', 'outline', 'report_type', 'tone', 'query_domains', 'max_results', 'detailed_max_subtopics', 'deep_depth', 'deep_breadth', 'deep_concurrency')}
    associations = build_associations(task['documents'])
    task = filter_payload(task)
    documents = []
    for source in task['documents']:
        if source.get('platform') == 'web' and not matches_domains(source.get('url'), brief.get('query_domains', [])):
            continue
        doc = {k: source[k] for k in ('document_id', 'platform', 'url', 'title',
            'description', 'content', 'abstract', 'snippet', 'published_at', 'read_depth',
            'evidence_ids', 'claims') if k in source}
        for key in ('segments', 'transcript_segments', 'subtitles'):
            if isinstance(source.get(key), list):
                doc[key] = [{k: v for k, v in item.items() if k in ('text', 'page', 'line_start', 'line_end', 'start', 'end')}
                            if isinstance(item, dict) else item for item in source[key]]
        if source.get('evidence_coverage'):
            doc['evidence_coverage'] = {k:source['evidence_coverage'][k] for k in ('schema_version','read_chars','covered_chars','complete','stored_windows','scope') if k in source['evidence_coverage']}
        if source.get('platform') == 'local':
            import hashlib
            import re
            doc['url'] = source['url'] if re.fullmatch(r'local://[a-f0-9]{64}', str(source.get('url', ''))) else 'local://' + hashlib.sha256(str(source['document_id']).encode()).hexdigest()
        documents.append(doc)
    allowed_ids = {d['document_id'] for d in documents}
    model_groups = []
    for group in associations['groups']:
        members = [m for m in group['members'] if m['document_id'] in allowed_ids]
        if members:
            model_groups.append({**group, 'members': members, 'omitted_member_count': len(group['members']) - len(members)})
    for doc in documents:
        doc['source_group_ids'] = [g['group_id'] for g in model_groups if any(m['document_id'] == doc['document_id'] for m in g['members'])]
        doc['source_independence'] = 'unverified'
        if doc.get('platform') == 'patents':
            doc['patent_family_status'] = associations['patent_family_status'].get(doc['document_id'], 'unknown')
    evidence = [{k: e[k] for k in ('evidence_id', 'document_id', 'quote', 'read_depth', 'evidence_schema_version', 'source_field_hash') if k in e}
                | {'locator': {k: v for k, v in e.get('locator', {}).items()
                               if k in ('field', 'start', 'end', 'page', 'line_start', 'line_end', 'claim_index')}}
                for e in task.get('evidence', []) if e.get('document_id') in allowed_ids]
    selection_fields = {}
    if task.get('evidence_schema_version') == 2:
        evidence, selection = select_model_evidence(brief, documents, evidence)
        selected_ids = {e['evidence_id'] for e in evidence}
        for doc in documents:
            doc['evidence_ids'] = [e['evidence_id'] for e in evidence if e['document_id'] == doc['document_id']]
            doc['evidence_windows'] = [e for e in evidence if e['document_id'] == doc['document_id']]
        for group in model_groups:
            for member in group['members']:member['evidence_ids'] = [i for i in member.get('evidence_ids',[]) if i in selected_ids]
        selection_fields = {'evidence_selection':selection}
    return dict(brief=brief, documents=documents, evidence=evidence, **selection_fields, source_selection=task['source_selection'],
                source_associations={'groups': model_groups, 'independence': 'unverified', 'policy': ASSOCIATION_POLICY})
