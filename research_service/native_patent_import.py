"""User-selected saved patent HTML, atomically attached to an immutable draft version.
No paths, fetches, browser execution, credentials, or live platform verification.
Only extracted text and digests are persisted; original HTML is discarded.
"""
import base64
import binascii
import hashlib
import uuid
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator
from .native_drafts import DraftPlan, carry_role_metadata
from .native_patent_routes import parse_patent_page, PatentPageError
from .native_research import NativeConflict, plan_hash
from .storage import now

MAX_HTML_BYTES = 2_000_000
MAX_IMPORTS = 10

class AddPatentImport(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_version: int = Field(ge=1)
    expected_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key: str = Field(pattern=r'^[a-f0-9]{32}$')
    platform: Literal['wipo', 'espacenet']
    official_url: str = Field(min_length=1, max_length=3000)
    expected_publication: str = Field(min_length=5, max_length=100)
    html_base64: str = Field(min_length=1, max_length=2_666_668)
    provided_by_user: Literal[True]

    @field_validator('provided_by_user', mode='before')
    @classmethod
    def explicit_user_selection(cls, value):
        if value is not True:
            raise ValueError('Explicit user-selected saved HTML is required.')
        return value

class RemovePatentImport(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    expected_version: int = Field(ge=1)
    expected_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


def parse_import(request):
    try:
        raw = base64.b64decode(request.html_base64, validate=True)
    except (ValueError, binascii.Error):
        raise PatentPageError('invalid_html_encoding') from None
    if not raw or len(raw) > MAX_HTML_BYTES:
        raise PatentPageError('invalid_content_size')
    try:
        text = raw.decode('utf-8-sig')
    except UnicodeError:
        raise PatentPageError('html_must_be_utf8') from None
    if '\x00' in text or text.lstrip().startswith(('%PDF-', 'PK\x03\x04')) or '<' not in text:
        raise PatentPageError('saved_html_required')
    parsed = parse_patent_page(request.platform, request.official_url, text, request.expected_publication)
    full_extracted = '\n\n'.join(value for value in (parsed['publication_number'], parsed['title'], parsed.get('abstract'), parsed.get('claims')) if value)
    truncated = bool(parsed.get('content_truncated')) or len(parsed.get('abstract') or '') > 6000 or len(parsed.get('claims') or '') > 24000
    parsed['abstract'] = (parsed.get('abstract') or '')[:6000] or None
    parsed['claims'] = (parsed.get('claims') or '')[:24000] or None
    extracted = '\n\n'.join(value for value in (parsed['publication_number'], parsed['title'], parsed.get('abstract'), parsed.get('claims')) if value)[:32000]
    truncated = truncated or len(full_extracted) > len(extracted)
    raw_digest = hashlib.sha256(raw).hexdigest()
    extracted_digest = hashlib.sha256(full_extracted.encode('utf-8')).hexdigest()
    usable = bool(parsed.get('abstract') or parsed.get('claims'))
    source = {**parsed, 'document_id': 'user_provided_patent:' + raw_digest,
              'original_id': parsed['publication_number'], 'source_url': request.official_url,
              'content': extracted if usable else '', 'read_depth': 'claims' if parsed.get('claims') else 'abstract' if parsed.get('abstract') else 'metadata',
              'content_truncated': truncated, 'extracted_characters': len(full_extracted), 'retained_characters': len(extracted) if usable else 0,
              'retained_sha256': hashlib.sha256(extracted.encode('utf-8')).hexdigest(),
              'text_limits': {'abstract': 6000, 'claims': 24000, 'content': 32000},
              'html_sha256': raw_digest, 'extracted_sha256': extracted_digest,
              'access_mode': 'user_provided_document', 'provenance': 'user_provided_publication_not_live_verified',
              'online_verified': False, 'automatic_fetch': False, 'native_search': False, 'usable_body': usable,
              'fetched_at': None, 'provided_at': now(), 'full_text': False, 'legal_status_verified': False}
    return source


def material_summary(source):
    return {key: source.get(key) for key in ('import_id', 'platform', 'title', 'publication_number', 'source_url', 'read_depth', 'usable_body', 'html_sha256', 'extracted_sha256', 'created_at', 'online_verified')}


class NativePatentImports:
    def __init__(self, drafts):
        self.drafts, self.store = drafts, drafts.store
        with self.store.lock, self.store.db:
            self.store.db.execute('CREATE TABLE IF NOT EXISTS native_patent_import_requests (request_key TEXT PRIMARY KEY, draft_id TEXT NOT NULL, signature TEXT NOT NULL, version INTEGER NOT NULL)')

    def add(self, draft_id, request: AddPatentImport):
        source = parse_import(request)
        signature = request.model_dump(exclude={'html_base64'}) | {'html_sha256': source['html_sha256']}
        digest = plan_hash(signature)
        with self.store.lock, self.store.db:
            prior_request = self.store.db.execute('SELECT draft_id,signature,version FROM native_patent_import_requests WHERE request_key=?', (request.idempotency_key,)).fetchone()
            if prior_request:
                if prior_request[0] != draft_id or prior_request[1] != digest:
                    raise NativeConflict('Import key belongs to another exact upload request.')
                return self.drafts.get(draft_id, prior_request[2])
            prior = self.drafts.get(draft_id)
            if prior['version'] != request.expected_version or prior['plan_hash'] != request.expected_hash:
                raise NativeConflict('Draft changed; reload before adding this saved document.')
            if request.platform not in prior['plan']['sources']:
                raise NativeConflict('Select this patent platform in the draft before attaching its saved document.')
            materials = self.drafts.material_sources(draft_id, prior['version'])
            if len(materials) >= MAX_IMPORTS:
                raise NativeConflict('At most ten saved patent documents may be attached to a draft.')
            if any(item['html_sha256'] == source['html_sha256'] and item['source_url'] == source['source_url'] for item in materials):
                raise NativeConflict('This exact saved patent document is already attached.')
            source.update(import_id=uuid.uuid4().hex, created_at=now())
            row = self.drafts._row(draft_id, prior['version'] + 1, DraftPlan.model_validate(prior['plan']), prior['manual_fields'], prior['created_at'])
            carry_role_metadata(row, prior)
            row['provided_sources'] = materials + [source]
            self.drafts._insert(row)
            self.store.db.execute('INSERT INTO native_patent_import_requests VALUES (?,?,?,?)', (request.idempotency_key, draft_id, digest, row['version']))
        return self.drafts.get(draft_id)

    def remove(self, draft_id, import_id, request: RemovePatentImport):
        with self.store.lock, self.store.db:
            prior = self.drafts.get(draft_id)
            if prior['version'] != request.expected_version or prior['plan_hash'] != request.expected_hash:
                raise NativeConflict('Draft changed; reload before removing this saved document.')
            materials = self.drafts.material_sources(draft_id, prior['version'])
            kept = [item for item in materials if item['import_id'] != import_id]
            if len(kept) == len(materials):
                raise KeyError(import_id)
            row = self.drafts._row(draft_id, prior['version'] + 1, DraftPlan.model_validate(prior['plan']), prior['manual_fields'], prior['created_at'])
            carry_role_metadata(row, prior)
            row['provided_sources'] = kept
            self.drafts._insert(row)
        return self.drafts.get(draft_id)
