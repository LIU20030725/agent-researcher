from typing import Literal
from pydantic import BaseModel, Field


class ResearchBrief(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    hard_conditions: list[str] = Field(default_factory=list, max_length=30)
    exclusions: list[str] = Field(default_factory=list, max_length=30)
    outline: list[str] = Field(default_factory=list, max_length=30)
    source_queries: dict[str, str] = Field(default_factory=dict, max_length=7)
    generate_report: bool = False
    sources: list[Literal['bilibili', 'web', 'x', 'youtube', 'patents', 'arxiv', 'local']] = Field(default_factory=lambda: ['bilibili'], min_length=1, max_length=7)
    max_source_calls: int = Field(default=3, ge=0, le=10)
    max_results: int = Field(default=2, ge=1, le=5)


class Revision(BaseModel):
    hard_conditions: list[str] = Field(max_length=30)
    exclusions: list[str] = Field(default_factory=list, max_length=30)
