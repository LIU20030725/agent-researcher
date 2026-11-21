"""Offline actual-service probe: unused prior budget vs explicit supplement budget."""
import asyncio
import hashlib
import html
import json
from pathlib import Path
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from research_service.models import ResearchBrief, Revision
from research_service.service import ResearchService
from research_service.storage import Store

class Fixture:
    def __init__(self): self.calls = []
    async def search(self, query, limit):
        self.calls.append('search')
        return [dict(document_id='bilibili:fixture', original_id='fixture', title='fixture', description='offline', read_depth='description', url='https://example.org/fixture')]
    async def fetch(self, identifier, query):
        self.calls.append('fetch')
        return dict(document_id='bilibili:fixture', original_id=identifier, title='fixture', description='offline detail', read_depth='description', url='https://example.org/fixture')

async def main():
    source = ROOT / 'research_service/service.py'
    before = hashlib.sha256(source.read_bytes()).hexdigest()
    with tempfile.TemporaryDirectory() as tmp:
        store = Store(str(Path(tmp) / 'tasks.db'))
        try:
            service = ResearchService(store)
            fixture = Fixture()
            service.source = fixture
            task = store.create(ResearchBrief(query='fixture', max_source_calls=5).model_dump())
            task.update(status='completed', calls_reserved=1)
            store.save(task)
            revised = service.revise(task['task_id'], Revision(hard_conditions=[], supplemental_queries={'bilibili':'supplement fixture'}, additional_source_calls=1))
            await service.workers[task['task_id']]
            final = store.get(task['task_id'])
            result = dict(requested_additional_calls=1, prior_unused_calls=4, actual_fixture_dispatches=fixture.calls, recorded_new_calls=final['revision_delta']['new_source_calls'], network_calls=0, source_before=before, source_after=hashlib.sha256(source.read_bytes()).hexdigest())
        finally:
            store.db.close()
    result['status'] = 'open' if len(result['actual_fixture_dispatches']) > 1 else 'not_reproduced'
    # A rerun prints new evidence; it must never overwrite the original finding.
    print(json.dumps(result))

asyncio.run(main())
