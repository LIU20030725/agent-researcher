from typing import Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator, model_validator
from datetime import date
from .domains import normalize_domains
from .host_discovery import HostDiscovery, validate_brief


class ResearchBrief(BaseModel):
    model_config = ConfigDict(extra='forbid')
    query: str = Field(min_length=1, max_length=2000)
    purpose: str = Field(default='', max_length=500)
    preferences: list[str] = Field(default_factory=list, max_length=30)
    region: str = Field(default='', max_length=100)
    language: str = Field(default='', max_length=50)
    date_from: str | None = None
    date_to: str | None = None
    hard_conditions: list[str] = Field(default_factory=list, max_length=30)
    exclusions: list[str] = Field(default_factory=list, max_length=30)
    outline: list[str] = Field(default_factory=list, max_length=30)
    source_queries: dict[str, str] = Field(default_factory=dict, max_length=7)
    generate_report: bool = False
    report_type: Literal['research_report', 'resource_report', 'detailed_report', 'deep'] = 'research_report'
    detailed_max_subtopics: Literal[1] = 1
    deep_depth: Literal[2] = 2
    deep_breadth: Literal[1] = 1
    deep_concurrency: Literal[1] = 1
    tone: Literal['Objective', 'Formal', 'Analytical', 'Persuasive', 'Informative', 'Explanatory', 'Descriptive', 'Critical', 'Comparative', 'Speculative', 'Reflective', 'Narrative', 'Humorous', 'Optimistic', 'Pessimistic'] = 'Objective'
    query_domains: list[str] = Field(default_factory=list, max_length=10)
    bilibili_backend: Literal['raw', 'cli'] = 'raw'
    web_backend: Literal['public', 'tavily'] = 'public'
    youtube_backend: Literal['official', 'public'] = 'official'
    patents_backend: Literal['serpapi', 'public'] = 'serpapi'
    local_files: list[str] = Field(default_factory=list, max_length=10)
    source_urls: list[str] = Field(default_factory=list, max_length=5)
    discovery_mode: Literal['plugin_search', 'selected_urls', 'host_discovered'] | None = None
    host_discovery: HostDiscovery | None = None
    sources: list[Literal['bilibili', 'web', 'x', 'youtube', 'patents', 'arxiv', 'local']] = Field(default_factory=lambda: ['bilibili'], min_length=1, max_length=7)
    max_source_calls: int = Field(default=3, ge=0, le=10)
    max_results: int = Field(default=2, ge=1, le=5)

    @field_validator('deep_depth', 'deep_breadth', 'deep_concurrency', mode='before')
    @classmethod
    def strict_deep_config(cls, value, info):
        expected = 2 if info.field_name == 'deep_depth' else 1
        if type(value) is not int or value != expected:
            raise ValueError('Only Deep depth2/breadth1/concurrency1 is supported.')
        return value

    @field_validator('detailed_max_subtopics', mode='before')
    @classmethod
    def strict_single_subtopic(cls, value):
        if type(value) is not int or value != 1:
            raise ValueError('Detailed supports exactly one integer subtopic.')
        return value

    @field_validator('date_from', 'date_to')
    @classmethod
    def valid_date(cls, value):
        if value is not None:
            if date.fromisoformat(value).isoformat() != value:
                raise ValueError('Dates must use YYYY-MM-DD format.')
        return value

    @field_validator('query_domains')
    @classmethod
    def valid_domains(cls, value):
        return normalize_domains(value)

    @model_validator(mode='after')
    def date_order(self):
        validate_brief(self)
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError('date_from must not be later than date_to')
        return self


class Revision(BaseModel):
    model_config = ConfigDict(extra='forbid')
    additional_source_urls: list[str] = Field(default_factory=list, max_length=5)
    hard_conditions: list[str] = Field(max_length=30)
    exclusions: list[str] = Field(default_factory=list, max_length=30)
    supplemental_queries: dict[Literal['bilibili', 'web', 'x', 'youtube', 'patents', 'arxiv', 'local'], str] = Field(default_factory=dict, max_length=7)
    additional_source_calls: int = Field(default=0, ge=0, le=10)


class Resume(BaseModel):
    model_config = ConfigDict(extra='forbid')
    additional_source_urls: list[str] = Field(default_factory=list, max_length=5)
    mode: Literal['sources', 'report', 'assessment'] = 'sources'
    supplemental_queries: dict[Literal['bilibili', 'web', 'x', 'youtube', 'patents', 'arxiv', 'local'], str] = Field(default_factory=dict, max_length=7)
    additional_source_calls: int = Field(default=0, ge=0, le=10)
    model_call_limit: int | None = Field(default=None, ge=1, le=10)

    @model_validator(mode='after')
    def explicit_stage_budget(self):
        if self.mode == 'sources':
            if (not (self.supplemental_queries or self.additional_source_urls or self.additional_source_calls) or (self.supplemental_queries and not self.additional_source_calls) or self.model_call_limit is not None):
                raise ValueError('Source resume requires explicit queries/source budget and no model budget.')
        elif self.model_call_limit is None or self.supplemental_queries or self.additional_source_calls or self.additional_source_urls:
            raise ValueError('Report resume requires explicit model_call_limit and no source requests.')
        return self
