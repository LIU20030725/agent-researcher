"""Offline clarification drafts and transactional launch outbox. No execution side effects.

Integration MUST insert the research task using outbox.task_id and mark_materialized
in the SAME SQLite transaction under store.lock. Only enqueue after commit. Recover
queued tasks using existing restart rules; never call service.create for an outbox row.
Host attestation is client-supplied evidence, not authentication of a human message.
"""
import hashlib
import json
import uuid
from datetime import datetime, timezone
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field, model_validator
from .models import ResearchBrief
from .arxiv import build_query
from .bilibili import SourceError


class Conflict(ValueError):
    status_code = 409


class InvalidLaunchRecord(ValueError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


class InvalidDraft(ValueError):
    status_code = 422


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class DraftBrief(ResearchBrief):
    model_config = ConfigDict(extra='forbid', strict=True)
    sources: list[Literal['bilibili','web','x','youtube','patents','arxiv','local']] = Field(default_factory=list, max_length=7)

    @model_validator(mode='after')
    def bounded_text(self):
        for name in ('hard_conditions','exclusions','outline','preferences','local_files','source_urls'):
            if any(not x.strip() or len(x) > 2000 for x in getattr(self, name)):
                raise ValueError('Empty or oversized list text')
        if any(k not in ('bilibili','web','x','youtube','patents','arxiv','local') or not v.strip() or len(v)>2000 for k,v in self.source_queries.items()):
            raise ValueError('Invalid source query')
        if not self.query.strip():
            raise ValueError('Empty query')
        return self


class UserEvidence(Strict):
    channel: Literal['host_attested','direct_ui']
    reference: str = Field(min_length=1, max_length=300)
    user_text: str = Field(min_length=1, max_length=4000)

    @model_validator(mode='after')
    def nonblank(self):
        if not self.reference.strip() or not self.user_text.strip():
            raise ValueError('User evidence must be nonblank')
        return self


class Question(Strict):
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    text: str = Field(min_length=1,max_length=1000)
    reason: str = Field(min_length=1,max_length=1000)
    blocking: bool = True


class Assumption(Strict):
    id: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,64}$')
    text: str = Field(min_length=1,max_length=1000)


class CreateDraft(Strict):
    raw_request: str = Field(min_length=1,max_length=12000)
    origin: Literal['codex_host','manual']
    brief: DraftBrief
    questions: list[Question] = Field(default_factory=list,max_length=12)
    assumptions: list[Assumption] = Field(default_factory=list,max_length=12)


class ConditionPatch(Strict):
    operation: Literal['add','replace','remove']
    condition_id: str | None = Field(default=None,max_length=64)
    kind: Literal['hard_conditions','exclusions'] | None = None
    text: str | None = Field(default=None,min_length=1,max_length=2000)
    evidence: UserEvidence

    @model_validator(mode='after')
    def shape(self):
        if self.operation == 'add':
            if self.condition_id is not None or self.kind is None or not self.text or not self.text.strip():
                raise ValueError('Add requires kind/text and no id')
        elif not self.condition_id or self.kind is not None:
            raise ValueError('Replace/remove require id and no kind')
        if self.operation == 'replace' and (not self.text or not self.text.strip()):
            raise ValueError('Replace requires text')
        if self.operation == 'remove' and self.text is not None:
            raise ValueError('Remove takes no text')
        return self


class Answer(Strict):
    resolution: Literal['resolved','needs_followup'] = 'needs_followup'
    id: str = Field(min_length=1,max_length=64)
    evidence: UserEvidence


class UpdateDraft(Strict):
    expected_version: int = Field(ge=1)
    # Full replacement of non-condition card fields; condition lists must remain identical.
    brief: DraftBrief | None = None
    condition_patches: list[ConditionPatch] = Field(default_factory=list,max_length=30)
    add_questions: list[Question] = Field(default_factory=list,max_length=12)
    add_assumptions: list[Assumption] = Field(default_factory=list,max_length=12)
    answers: list[Answer] = Field(default_factory=list,max_length=12)
    accept_assumptions: list[Answer] = Field(default_factory=list,max_length=12)


class StartDraft(Strict):
    expected_version: int = Field(ge=1)
    brief_hash: str = Field(pattern=r'^[a-f0-9]{64}$')
    idempotency_key: str = Field(pattern=r'^[a-zA-Z0-9_-]{1,100}$')
    basis: Literal['clear_original_request','explicit_current_card']
    evidence: UserEvidence


class LaunchAuthorization(UserEvidence):
    basis: Literal['clear_original_request','explicit_current_card']


class PreparedLaunch(Strict):
    launch_id: str = Field(pattern=r'^[0-9a-f]{32}$')
    task_id: str = Field(pattern=r'^[0-9a-f]{32}$')
    draft_id: str = Field(pattern=r'^[0-9a-f]{32}$')
    draft_version: int = Field(ge=1)
    brief_hash: str = Field(pattern=r'^[0-9a-f]{64}$')
    brief: DraftBrief
    authorization: LaunchAuthorization
    dispatch_allowed: Literal[False]


def execution_validation(brief):
    """Pure preflight using the exact arXiv execution parser; never rewrite input."""
    errors = []
    if 'arxiv' in brief.get('sources', []):
        query = brief.get('source_queries', {}).get('arxiv', brief['query'])
        try:
            build_query(query)
        except SourceError as exc:
            errors.append(dict(code='arxiv_query_invalid', field='source_queries.arxiv', message=exc.message))
    return dict(valid=not errors, errors=errors, scope='current_execution_rules')


def _json(value):
    return json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'))


def _id(value):
    if not isinstance(value,str) or len(value)!=32 or any(c not in '0123456789abcdef' for c in value):
        raise InvalidDraft('Invalid opaque id')
    return value


def _stamp():
    return datetime.now(timezone.utc).isoformat()


class ClarificationStore:
    def __init__(self, store):
        self.db, self.lock = store.db, store.lock
        with self.lock:
            if self.db.in_transaction:
                raise Conflict('Initialize outside a caller transaction')
            self.db.execute('CREATE TABLE IF NOT EXISTS clarification_drafts(id TEXT PRIMARY KEY, data TEXT NOT NULL)')
            self.db.execute('CREATE TABLE IF NOT EXISTS clarification_versions(id TEXT, version INTEGER, data TEXT NOT NULL, PRIMARY KEY(id,version))')
            self.db.execute('CREATE TABLE IF NOT EXISTS clarification_outbox(id TEXT PRIMARY KEY, draft_id TEXT UNIQUE NOT NULL, idem TEXT UNIQUE NOT NULL, fingerprint TEXT NOT NULL, state TEXT NOT NULL, data TEXT NOT NULL)')
            self.db.execute('CREATE TABLE IF NOT EXISTS clarification_launch_errors(outbox_rowid INTEGER PRIMARY KEY, id TEXT, code TEXT NOT NULL, recorded_at TEXT NOT NULL)')
            self.db.commit()

    def _begin(self):
        if self.db.in_transaction:
            raise Conflict('Unexpected caller transaction')
        self.db.execute('BEGIN IMMEDIATE')

    def _get(self, draft_id):
        row=self.db.execute('SELECT data FROM clarification_drafts WHERE id=?',(_id(draft_id),)).fetchone()
        if not row: raise KeyError(draft_id)
        return json.loads(row[0])

    def _save(self, draft):
        self.db.execute('INSERT OR REPLACE INTO clarification_drafts VALUES(?,?)',(draft['draft_id'],_json(draft)))
        self.db.execute('INSERT INTO clarification_versions VALUES(?,?,?)',(draft['draft_id'],draft['version'],_json(draft)))

    def _validate(self, d):
        if len(d['questions'])>12 or len(d['assumptions'])>12 or len(d['conditions'])>100:
            raise InvalidDraft('Draft collection limit exceeded')
        brief=dict(d['brief'])
        for kind in ('hard_conditions','exclusions'):
            brief[kind]=[c['text'] for c in d['conditions'] if c['kind']==kind and c['active']]
        d['brief']=DraftBrief.model_validate(brief).model_dump()
        blockers=[q['id'] for q in d['questions'] if q['blocking'] and (q['answer'] is None or q['answer']['resolution'] != 'resolved')]
        blockers += [a['id'] for a in d['assumptions'] if a['acceptance'] is None or a['acceptance']['resolution'] != 'resolved']
        if not d['brief']['sources']: blockers.append('sources_required')
        d['execution_validation']=execution_validation(d['brief'])
        blockers += [e['code'] for e in d['execution_validation']['errors']]
        d['blockers']=blockers
        d['status']='needs_input' if blockers else 'ready'
        material={k:d[k] for k in ('raw_request','origin','brief','conditions','questions','assumptions')}
        d['brief_hash']=hashlib.sha256(_json(material).encode()).hexdigest()
        if len(_json(d).encode())>200000: raise InvalidDraft('Draft too large')
        return d

    def create(self, request):
        r=CreateDraft.model_validate(request)
        if not r.raw_request.strip(): raise InvalidDraft('Empty original request')
        def unique(items):
            if len({x.id for x in items})!=len(items): raise InvalidDraft('Duplicate item id')
        unique(r.questions);unique(r.assumptions)
        d=dict(draft_id=uuid.uuid4().hex,version=1,created_at=_stamp(),raw_request=r.raw_request,origin=r.origin,
            brief=r.brief.model_dump(),conditions=[],questions=[dict(**q.model_dump(),answer=None) for q in r.questions],
            assumptions=[dict(**a.model_dump(),acceptance=None) for a in r.assumptions],patch_log=[])
        for kind in ('hard_conditions','exclusions'):
            for text in d['brief'][kind]:
                if text not in r.raw_request:
                    raise InvalidDraft('Initial conditions must preserve verbatim request text; use explicit user patch for additions')
                d['conditions'].append(dict(id=uuid.uuid4().hex,kind=kind,original_text=text,text=text,active=True,origin='initial_request'))
        self._validate(d)
        with self.lock:
            self._begin()
            try:self._save(d);self.db.commit()
            except BaseException:self.db.rollback();raise
        return d

    def read(self,draft_id,version=None):
        with self.lock:
            if version is None:return self._get(draft_id)
            if type(version) is not int or version<1:raise InvalidDraft('Invalid version')
            row=self.db.execute('SELECT data FROM clarification_versions WHERE id=? AND version=?',(_id(draft_id),version)).fetchone()
            if not row:raise KeyError((draft_id,version))
            return json.loads(row[0])

    def update(self,draft_id,request):
        r=UpdateDraft.model_validate(request)
        with self.lock:
            self._begin()
            try:
                d=self._get(draft_id)
                if d['version']!=r.expected_version or d['status']=='consumed':raise Conflict('Stale version or consumed draft')
                if r.brief is not None:
                    brief=r.brief.model_dump()
                    if d['brief'].get('host_discovery') and not brief.get('host_discovery'):
                        raise InvalidDraft('Retain existing host discovery in a full brief update; omission must not erase provenance.')
                    if any(brief[k]!=d['brief'][k] for k in ('hard_conditions','exclusions')):
                        raise InvalidDraft('Conditions require explicit user patch')
                    d['brief']=brief
                for p in r.condition_patches:
                    if p.operation=='add':
                        d['conditions'].append(dict(id=uuid.uuid4().hex,kind=p.kind,original_text=p.text,text=p.text,active=True,origin='user_patch'))
                    else:
                        c=next((x for x in d['conditions'] if x['id']==p.condition_id and x['active']),None)
                        if c is None:raise InvalidDraft('Unknown/inactive condition')
                        if p.operation=='remove':c['active']=False
                        else:c['text']=p.text
                    d['patch_log'].append(p.model_dump())
                for key,items,field in [('questions',r.add_questions,'answer'),('assumptions',r.add_assumptions,'acceptance')]:
                    for item in items:
                        if any(x['id']==item.id for x in d[key]):raise InvalidDraft('Cannot replace an existing question/assumption')
                        d[key].append(dict(**item.model_dump(),**{field:None}))
                for key,items,field in [('questions',r.answers,'answer'),('assumptions',r.accept_assumptions,'acceptance')]:
                    for item in items:
                        target=next((x for x in d[key] if x['id']==item.id),None)
                        if target is None:raise InvalidDraft('Unknown answer/assumption id')
                        target[field]={'evidence':item.evidence.model_dump(),'resolution':item.resolution}
                d['version']+=1
                self._validate(d);self._save(d);self.db.commit()
                return d
            except BaseException:self.db.rollback();raise

    def consume(self,draft_id,request):
        """Atomically authorize once and prepare outbox; NEVER dispatch a task."""
        r=StartDraft.model_validate(request);_id(draft_id)
        fingerprint=hashlib.sha256(_json(dict(draft_id=draft_id,request=r.model_dump())).encode()).hexdigest()
        with self.lock:
            self._begin()
            try:
                prior=self.db.execute('SELECT fingerprint,data,state FROM clarification_outbox WHERE idem=?',(r.idempotency_key,)).fetchone()
                if prior:
                    if prior[0]!=fingerprint:raise Conflict('Idempotency key reused for different request')
                    if prior[2]=='quarantined':raise Conflict('Launch quarantined; manual review required; no dispatch')
                    result=json.loads(prior[1]);result.update(newly_prepared=False,outbox_state=prior[2]);self.db.commit();return result
                d=self._get(draft_id)
                if d['version']!=r.expected_version or d['brief_hash']!=r.brief_hash or d['status']=='consumed':raise Conflict('Stale confirmation or consumed draft')
                validation=execution_validation(d['brief'])
                if not validation['valid']:raise InvalidDraft(validation['errors'][0]['message'])
                if d['status']!='ready' or d['blockers']:raise InvalidDraft('Unresolved questions/assumptions or missing sources')
                if r.basis=='clear_original_request' and (d['version']!=1 or d['questions'] or d['assumptions'] or r.evidence.user_text!=d['raw_request']):
                    raise InvalidDraft('Clear original authorization requires unchanged original request')
                # Preserve the signed historical field set when new optional backend defaults are introduced.
                brief=ResearchBrief.model_validate(d['brief']).model_dump(exclude_unset=True)
                launch=dict(launch_id=uuid.uuid4().hex,task_id=uuid.uuid4().hex,draft_id=draft_id,draft_version=d['version'],brief_hash=d['brief_hash'],brief=brief,
                    authorization=dict(basis=r.basis,**r.evidence.model_dump()),dispatch_allowed=False)
                self.db.execute('INSERT INTO clarification_outbox VALUES(?,?,?,?,?,?)',(launch['launch_id'],draft_id,r.idempotency_key,fingerprint,'prepared',_json(launch)))
                d['status']='consumed';d['launch_id']=launch['launch_id'];d['authorization']=launch['authorization']
                self.db.execute('UPDATE clarification_drafts SET data=? WHERE id=?',(_json(d),draft_id))
                self.db.commit();return dict(launch,newly_prepared=True,outbox_state='prepared')
            except BaseException:self.db.rollback();raise

    def pending_launch_ids(self):
        # Do not decode a whole batch before isolating individual invalid records.
        with self.lock:
            return [r[0] for r in self.db.execute("SELECT id FROM clarification_outbox WHERE state='prepared' ORDER BY rowid LIMIT 100")]

    def quarantine_launch(self, launch_id, code):
        """Retain the original outbox bytes; atomically flag only still-prepared rows."""
        with self.lock:
            self._begin()
            try:
                self.db.execute("INSERT INTO clarification_launch_errors SELECT rowid,id,?,? FROM clarification_outbox WHERE id IS ? AND state='prepared'",(code,_stamp(),launch_id))
                changed=self.db.execute("UPDATE clarification_outbox SET state='quarantined' WHERE id IS ? AND state='prepared'",(launch_id,)).rowcount
                self.db.commit()
                return bool(changed)
            except BaseException:
                self.db.rollback();raise

    def launch_errors(self):
        with self.lock:
            return [dict(launch_id=r[0],code=r[1],recorded_at=r[2],state=r[3],outbox_rowid=r[4]) for r in self.db.execute("SELECT e.id,e.code,e.recorded_at,o.state,e.outbox_rowid FROM clarification_launch_errors e JOIN clarification_outbox o ON o.rowid=e.outbox_rowid ORDER BY e.recorded_at,e.id LIMIT 100")]

    def pending_launches(self):
        with self.lock:
            return [json.loads(r[0]) for r in self.db.execute("SELECT data FROM clarification_outbox WHERE state='prepared' ORDER BY rowid LIMIT 100")]

    def mark_materialized_in_transaction(self,launch_id):
        """Caller holds store.lock + BEGIN IMMEDIATE, inserts fixed task_id first.
        This ack must share that transaction; do not enqueue until commit.
        It deliberately does not inspect or write the existing tasks table.
        """
        _id(launch_id)
        if not self.db.in_transaction:raise Conflict('Materialization must share caller task-insert transaction')
        cursor=self.db.execute("UPDATE clarification_outbox SET state='materialized' WHERE id=? AND state='prepared'",(launch_id,))
        if cursor.rowcount!=1:raise Conflict('Outbox absent or already materialized')
