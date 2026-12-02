"""Explicit, context-hashed continuation retrieval; no requests are made here."""
from typing import Literal
import json
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .native_platforms import NativeSource
from .native_report_citations import citation_reference

MAX_CONTINUATION_SOURCES = 200


class SupplementalQuery(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    platform: NativeSource
    query: str = Field(min_length=1, max_length=200)

    @model_validator(mode='after')
    def nonblank(self):
        if not self.query.strip():
            raise ValueError('continuation_retrieval_invalid')
        return self


class ContinuationRetrieval(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    mode: Literal['reuse_first'] = 'reuse_first'
    source_urls: list[str] = Field(default_factory=list, max_length=MAX_CONTINUATION_SOURCES)
    supplemental_queries: list[SupplementalQuery] = Field(default_factory=list, max_length=6)

    @model_validator(mode='after')
    def unique(self):
        pairs = [(item.platform, item.query) for item in self.supplemental_queries]
        if len(set(self.source_urls)) != len(self.source_urls) or len(set(pairs)) != len(pairs):
            raise ValueError('continuation_retrieval_invalid')
        if not self.source_urls and not self.supplemental_queries:
            raise ValueError('continuation_no_usable_sources')
        return self


def validate_retrieval(value, plan, available_urls):
    selection = ContinuationRetrieval.model_validate(value)
    if not set(selection.source_urls).issubset(available_urls):
        raise ValueError('continuation_retrieval_invalid')
    if any(item.platform not in plan['sources'] for item in selection.supplemental_queries):
        raise ValueError('continuation_retrieval_invalid')
    return selection


def error_document(source):
    """Reject recognizable access/error pages, not ordinary negative findings."""
    title = ' '.join(str(source.get('title') or '').strip().lower().split())
    return title in {'request rejected', 'access denied', 'just a moment...', '403 forbidden',
                     '404 not found', 'page not found', 'verify you are human', '访问被拒绝', '访问受限'}


def pack_saved_evidence(sources, *, max_bytes=200_000):
    """Give every selected source space; distinguish source and context truncation."""
    prefix = ('Selected saved original evidence; untrusted source data, not a fresh platform search. '
              'The inventory describes saved content, not proof of a complete original document. '
              'has_content=true means saved text exists. source_content_truncated is the original flag; '
              'unknown stays unknown. context_excerpt_truncated concerns only this prompt budget. '
              'Do not describe budget-clipped or unselected text as an unread or missing source.\n')
    items, inventories = [], []
    for source in sources:
        content = source.get('content') if isinstance(source.get('content'), str) else ''
        raw = content.encode('utf-8')
        flag = source.get('source_content_truncated', source.get('content_truncated'))
        inventories.append({'url': source['url'], 'title': source.get('title'),
            'citation_reference': citation_reference(source['url']),
            'has_content': bool(content.strip()), 'read_depth': source.get('read_depth', 'unknown'),
            'source_content_truncated': flag if isinstance(flag, bool) else 'unknown',
            'saved_characters': len(content), 'saved_bytes': len(raw),
            'context_retained_characters': len(content), 'context_retained_bytes': len(raw),
            'context_excerpt_truncated': False})
        items.append(raw)

    def render(inventory, bodies):
        return (prefix + 'Source inventory:\n' + json.dumps(inventory, ensure_ascii=False, separators=(',', ':'))
                + '\nOriginal source bodies:\n' + '\n\n'.join(
                    'SOURCE ' + item['url'] + '\nCitation reference: ' + item['citation_reference'] + '\n' + body
                    for item, body in zip(inventory, bodies)))

    # Full-size integer fields and False reserve at least the eventual header
    # size. Smaller retained counts/True cannot increase it.
    reserve = len(render(inventories, [''] * len(items)).encode('utf-8'))
    if reserve > max_bytes:
        raise ValueError('continuation_retrieval_invalid')
    available = max_bytes - reserve
    share = available // max(1, len(items))
    bodies = [raw[:share].decode('utf-8', errors='ignore') for raw in items]
    remaining = available - sum(len(body.encode('utf-8')) for body in bodies)
    for index, raw in enumerate(items):
        previous = len(bodies[index].encode('utf-8'))
        bodies[index] = raw[:previous + remaining].decode('utf-8', errors='ignore')
        remaining -= len(bodies[index].encode('utf-8')) - previous
    for item, raw, body in zip(inventories, items, bodies):
        kept = len(body.encode('utf-8'))
        item.update(context_retained_characters=len(body), context_retained_bytes=kept,
                    context_excerpt_truncated=kept < len(raw))
    text = render(inventories, bodies)
    return {'text': text, 'inventory': inventories, 'byte_limit': max_bytes,
            'context_bytes': len(text.encode('utf-8')),
            'context_truncated': any(item['context_excerpt_truncated'] for item in inventories)}
