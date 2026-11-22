"""Bounded client-declared discovery provenance; no search, credentials or verification."""
import json
import re
from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator, field_validator
from .web import validate_url
from .bilibili import SourceError
from .domains import matches_domains


def public_url(value):
    try:
        url = validate_url(value)
    except SourceError as exc:
        raise ValueError(exc.message) from None
    from urllib.parse import parse_qsl, urlsplit
    if any(k.lower() in ('token','api_key','apikey','access_token','auth_token','ct0','cookie','authorization','visitordata','visitor_data','signature') for k, _ in parse_qsl(urlsplit(url).query)):
        raise ValueError('Credential/visitor-bearing URLs are not discovery metadata.')
    return url


class Bounded(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)

    @model_validator(mode='after')
    def no_credential_text(self):
        for value in self.__dict__.values():
            if isinstance(value, str) and re.search(r'(?i)(?:authorization\s*:\s*bearer|cookie\s*:|(?:auth_token|access_token|api_key|ct0|visitorData)\s*=)', value):
                raise ValueError('Do not include credential/header/visitor material in discovery metadata.')
        return self


class DiscoveryCandidate(Bounded):
    result_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    rank: int = Field(ge=1, le=10000)
    url: str = Field(min_length=1, max_length=2000)
    title: str = Field(default='', max_length=300)
    snippet: str = Field(default='', max_length=1000)
    selected: bool
    selection_reason: str = Field(min_length=1, max_length=500)

    @field_validator('url')
    @classmethod
    def safe_url(cls, value):
        public_url(value)
        return value  # Preserve original returned URL; matching uses canonical URL.

    @field_validator('selection_reason')
    @classmethod
    def reason_not_blank(cls, value):
        if not value.strip(): raise ValueError('Selection reason must be explicit.')
        return value


class DiscoveryRun(Bounded):
    run_id: str = Field(pattern=r'^[A-Za-z0-9_-]{1,64}$')
    query: str = Field(min_length=1, max_length=2000)
    observed_at: str = Field(min_length=1, max_length=40)
    tool_name: str = Field(min_length=1, max_length=100)
    call_reference: str | None = Field(default=None, min_length=1, max_length=300)
    reference_kind: Literal['tool_call','contextual','unavailable']
    outcome: Literal['results','empty','failed','unknown']
    results: list[DiscoveryCandidate] = Field(max_length=10)
    returned_count: int = Field(ge=0, le=10000)
    omitted_count: int = Field(ge=0, le=10000)
    receipt_hash: str | None = Field(default=None, pattern=r'^[0-9a-f]{64}$')

    @model_validator(mode='after')
    def consistent_run(self):
        try:
            stamp = datetime.fromisoformat(self.observed_at.replace('Z','+00:00'))
            if stamp.tzinfo is None: raise ValueError()
        except ValueError: raise ValueError('observed_at must be an ISO timestamp with timezone.') from None
        if not self.query.strip() or not self.tool_name.strip(): raise ValueError('Query/tool must not be blank.')
        if self.reference_kind == 'unavailable':
            if self.call_reference is not None or self.receipt_hash is not None: raise ValueError('Unavailable reference cannot claim a receipt.')
        elif not self.call_reference or not self.call_reference.strip(): raise ValueError('Provide an honest call/context reference.')
        if self.returned_count != len(self.results) + self.omitted_count: raise ValueError('Candidate and omitted counts must match returned_count.')
        if len({r.rank for r in self.results}) != len(self.results) or any(r.rank > self.returned_count for r in self.results): raise ValueError('Candidate ranks must be unique within returned results.')
        if self.outcome != 'results' and any(c.selected for c in self.results): raise ValueError('Failed/unknown/empty runs cannot authorize selected discovery candidates; keep them unselected.')
        if self.outcome == 'empty' and self.returned_count or self.outcome == 'results' and not self.results: raise ValueError('Outcome contradicts candidates.')
        return self


class DiscoveryAccounting(Bounded):
    host_tool_calls_observed: int = Field(ge=1, le=2)
    underlying_provider_requests: int | None = Field(default=None, ge=0, le=10000)
    non_token_fee_status: Literal['verified_no_incremental','unknown','incurs_fee'] = 'unknown'
    fee_basis_reference: str | None = Field(default=None, min_length=1, max_length=300)

    @model_validator(mode='after')
    def fee_declaration_basis(self):
        if self.non_token_fee_status != 'unknown' and (not self.fee_basis_reference or not self.fee_basis_reference.strip()):
            raise ValueError('A known-fee declaration requires an actual basis reference; it remains client-declared.')
        return self


class HostDiscovery(Bounded):
    schema_version: Literal[1]
    host: Literal['codex']
    trust: Literal['host_attested','receipt_available']
    runs: list[DiscoveryRun] = Field(min_length=1, max_length=2)
    accounting: DiscoveryAccounting

    @field_validator('schema_version', mode='before')
    @classmethod
    def integer_version(cls, value):
        if type(value) is not int: raise ValueError('schema_version must be integer1.')
        return value

    @model_validator(mode='after')
    def bounded_relationships(self):
        if len({r.run_id for r in self.runs}) != len(self.runs): raise ValueError('Duplicate run_id.')
        ids = [c.result_id for r in self.runs for c in r.results]
        if len(ids) != len(set(ids)): raise ValueError('result_id must be unique across discovery runs.')
        if self.accounting.host_tool_calls_observed != len(self.runs): raise ValueError('Observed host call count must equal recorded runs.')
        if self.trust == 'receipt_available' and any(r.reference_kind != 'tool_call' or not r.call_reference for r in self.runs):
            raise ValueError('receipt_available requires actual declared tool-call references; use host_attested when unavailable.')
        return self


def validate_brief(brief):
    mode, record = brief.discovery_mode, brief.host_discovery
    if mode == 'host_discovered':
        if record is None or 'web' not in brief.sources or not brief.source_urls:
            raise ValueError('host_discovered requires web, selected source_urls and host_discovery.')
        selected = {public_url(c.url) for r in record.runs for c in r.results if c.selected}
        supplied = {public_url(url) for url in brief.source_urls}
        if not selected or selected != supplied: raise ValueError('Selected candidate URLs must exactly match source_urls after canonicalization.')
        if any(not matches_domains(url, brief.query_domains) for url in supplied): raise ValueError('Selected discovery URL outside query_domains.')
    elif record is not None:
        raise ValueError('host_discovery requires explicit host_discovered mode.')
    elif mode == 'selected_urls' and ('web' not in brief.sources or not brief.source_urls):
        raise ValueError('selected_urls requires web and source_urls.')
    elif mode == 'plugin_search' and brief.source_urls:
        raise ValueError('plugin_search conflicts with source_urls; use selected_urls or omit mode for legacy behavior.')


def result_ids(brief, url):
    record = brief.get('host_discovery')
    if brief.get('discovery_mode') != 'host_discovered' or not record: return []
    canonical = validate_url(url)
    return [c['result_id'] for run in record['runs'] for c in run['results'] if c['selected'] and validate_url(c['url']) == canonical]


def export_provenance(task):
    record = task.get('brief', {}).get('host_discovery')
    if not record: return None
    return {'scope':'Client-declared host discovery, not authenticated; snippets are not fetched body or model evidence. Plugin requests exclude host calls; fee declarations are not billing verification.',
            'discovery_mode':task['brief'].get('discovery_mode'), 'host':record['host'], 'trust':record['trust'], 'accounting':record['accounting'],
            'runs':[{**{k:v for k,v in run.items() if k!='results'}, 'results':[{k:v for k,v in c.items() if k not in ('snippet','title')} for c in run['results']]} for run in record['runs']],
            'plugin_reads':(task.get('host_discovery_reads') or []) + (task.get('url_ingestion') or []),
            'plugin_source_calls_reserved':task.get('calls_reserved'), 'plugin_scope':'All plugin sources; not host search calls'}


def markdown_provenance(task):
    value=export_provenance(task)
    if value is None: return ''
    encoded = json.dumps(value,ensure_ascii=False,indent=2)
    fence = '`' * max(3, 1 + max((len(m.group()) for m in re.finditer(r'`+', encoded)), default=0))
    return '\n\n## Host discovery provenance (client-declared; not body evidence)\n\n'+fence+'json\n'+encoded+'\n'+fence+'\n'
