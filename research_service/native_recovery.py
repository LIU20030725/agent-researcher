"""Explicit, context-hashed continuation retrieval; no requests are made here."""
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator

from .native_platforms import NativeSource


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
    source_urls: list[str] = Field(default_factory=list, max_length=200)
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
