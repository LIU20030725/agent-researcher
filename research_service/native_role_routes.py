"""Shared Standalone and MCP App role-planning routes."""
from typing import Annotated

from fastapi import APIRouter, Path

from .native_roles import RoleApplyRequest, RolePreviewRequest, role_catalog

DraftId = Annotated[str, Path(pattern=r'^[a-f0-9]{32}$')]


def create_router(drafts):
    router = APIRouter(prefix='/api/native')

    @router.get('/research-roles')
    async def get_research_roles():
        return role_catalog()

    @router.post('/drafts/{draft_id}/role-preview')
    async def preview_draft_role(draft_id: DraftId, body: RolePreviewRequest):
        return drafts.preview_role(draft_id, body)

    @router.post('/drafts/{draft_id}/role-apply')
    async def apply_draft_role(draft_id: DraftId, body: RoleApplyRequest):
        return drafts.apply_role(draft_id, body)

    return router
