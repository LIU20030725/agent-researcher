"""Offline checks for draft promotion and configured frontend navigation."""
import json
import os
import socket
import tempfile
from pathlib import Path
from unittest.mock import patch

from research_service.storage import Store
from research_service.native_research import NativeResearch, NativeConflict
from research_service.native_drafts import NativeDrafts, CreateNativeDraft, UpdateNativeDraft
from research_service.native_projects import NativeProjects, PromoteDraftInput, NodeInput
from research_service.native_preview import preview_links

checks = []
def conflict(fn):
    try:
        fn()
    except NativeConflict:
        return
    raise AssertionError("Expected conflict")

with tempfile.TemporaryDirectory() as directory, patch.object(socket, "create_connection", side_effect=AssertionError("No network")):
    store = Store(str(Path(directory)/"test.sqlite3"))
    native = NativeResearch(store, spawn=lambda *a, **kw: (_ for _ in ()).throw(AssertionError("No dispatch")))
    drafts = NativeDrafts(native)
    projects = NativeProjects(drafts)
    draft = drafts.create(CreateNativeDraft(plan={"query":"Joint motors", "outline":["Types"], "sources":["web"]}, manual_fields=["sources"]))
    original = store.db.execute("SELECT data FROM native_draft_versions WHERE id=?", (draft["draft_id"],)).fetchall()
    request = PromoteDraftInput(title="Joint motors", expected_version=draft["version"], expected_hash=draft["plan_hash"])
    conflict(lambda: projects.promote_draft(draft["draft_id"], request.model_copy(update={"expected_version":2})))
    conflict(lambda: projects.promote_draft(draft["draft_id"], request.model_copy(update={"expected_hash":"0"*64})))
    assert projects.library()["nodes"] == []
    checks.append("stale version/hash rejected without root creation")
    result = projects.promote_draft(draft["draft_id"], request)
    assert original == store.db.execute("SELECT data FROM native_draft_versions WHERE id=?", (draft["draft_id"],)).fetchall()
    assert result["draft"]["plan_hash"] == draft["plan_hash"]
    assert result["draft"]["manual_fields"] == ["sources"]
    assert result["draft"]["draft_id"] == draft["draft_id"]
    checks.append("same draft bytes, hash, ID, manual fields preserved")
    replay = projects.promote_draft(draft["draft_id"], request)
    assert replay["node"]["node_id"] == result["node"]["node_id"]
    assert len(projects.library()["nodes"]) == 1
    conflict(lambda: projects.promote_draft(draft["draft_id"], request.model_copy(update={"title":"Different"})))
    checks.append("identical replay stable, changed association rejected")
    linked = projects.create(NodeInput(title="Already linked"))
    conflict(lambda: projects.promote_draft(linked["draft"]["draft_id"], PromoteDraftInput(title="Bad", expected_version=1, expected_hash=linked["draft"]["plan_hash"])))
    launched = drafts.create(CreateNativeDraft())
    store.db.execute("INSERT INTO native_draft_launches VALUES (?,?,?)", (launched["draft_id"],1,json.dumps({"plan_id":"a"*32,"request":{"idempotency_key":"b"*32}})))
    store.db.commit()
    conflict(lambda: projects.promote_draft(launched["draft_id"], PromoteDraftInput(title="Bad", expected_version=1, expected_hash=launched["plan_hash"])))
    checks.append("linked and previously launched drafts rejected")
    with patch.dict(os.environ, {"RESEARCH_UI_ORIGIN":"http://127.0.0.1:3100", "RESEARCH_SERVICE_URL":"http://127.0.0.1:8774"}):
        links = preview_links(result)
        assert links["view_url"].startswith("http://127.0.0.1:3100/native/projects/")
        assert links["preview"]["kind"] == "project_canvas"
        assert links["preview"]["origin_status"] == "configured"
        assert draft["draft_id"] in links["draft_url"]
        assert "root_id=" in links["draft_url"]
        report = preview_links({"task_id":"c"*32,"node":result["node"]})
        assert report["preview"]["kind"] == "report_canvas"
        assert "node_id=" in report["report_url"]
        assert preview_links(draft)["preview"]["kind"] == "draft_preview"
        assert "preview" not in result
    checks.append("frontend origin separated, project/draft/report links exact, response unmutated")
    for invalid in ("https://example.com", "http://127.0.0.1:3100/path", "http://user@127.0.0.1:3100", "http://localhost"):
        with patch.dict(os.environ, {"RESEARCH_UI_ORIGIN":invalid}):
            try: preview_links(result)
            except ValueError: pass
            else: raise AssertionError(invalid)
    assert not native.workers
    assert store.db.execute("SELECT COUNT(*) FROM native_tasks").fetchone()[0] == 0
    checks.append("invalid frontend origins rejected; zero tasks/workers")
    store.db.close()
print(json.dumps({"passed":len(checks), "checks":checks, "model_calls":0,"source_calls":0,"scope":"temporary SQLite and pure MCP link enrichment; not browser acceptance"}, ensure_ascii=False, indent=2))
