"""Ephemeral, capability-scoped local webpage -> MCP App handoff queue.

This queue never launches research or sends host messages. The connected MCP
App is the only receiver, and claims are at-most-once (including uncertainty).
"""
import hashlib
import secrets
import threading
import time
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field


class RelayInput(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Exchange(RelayInput):
    code: str = Field(pattern=r'^[a-f0-9]{64}$')


class Sender(RelayInput):
    sender_token: str = Field(pattern=r'^[a-f0-9]{64}$')


class Receiver(RelayInput):
    receiver_token: str = Field(pattern=r'^[a-f0-9]{64}$')


class Enqueue(Sender):
    request_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    draft_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    version: int = Field(ge=1)
    expected_hash: str = Field(pattern=r'^[a-f0-9]{64}$')


class Result(Sender):
    request_id: str = Field(pattern=r'^[a-f0-9]{32}$')


class Ack(Receiver):
    request_id: str = Field(pattern=r'^[a-f0-9]{32}$')
    outcome: str = Field(pattern=r'^(received|failed|unknown)$')


def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()


class HandoffRelay:
    LEASE = 20
    PAIR_TTL = 60
    TTL = 7200
    QUEUE_TTL = 30
    ACK_TTL = 16

    def __init__(self, read_draft, clock=time.monotonic):
        self.read_draft, self.clock = read_draft, clock
        self.bindings = {}
        self.lock = threading.RLock()

    def _expire(self):
        now = self.clock()
        for key, binding in list(self.bindings.items()):
            if now >= binding['expires']:
                del self.bindings[key]
                continue
            if now >= binding['code_expires']:
                binding['code'] = None
            for item in binding['requests'].values():
                if item['status'] == 'queued' and now >= item['deadline']:
                    item.update(status='expired', error='request_expired')
                if item['status'] == 'dispatching' and now >= item['ack_deadline']:
                    item.update(status='unknown', error='host_result_unknown')

    def create(self):
        with self.lock:
            self._expire()
            if len(self.bindings) >= 128:
                raise HTTPException(429, 'relay_capacity')
            receiver, code = secrets.token_hex(32), secrets.token_hex(32)
            now = self.clock()
            self.bindings[digest(receiver)] = dict(code=digest(code), code_expires=now+self.PAIR_TTL,
                sender=None, expires=now+self.TTL, lease=0, requests={})
            return dict(receiver_token=receiver, code=code, expires_in=self.TTL,
                        pair_expires_in=self.PAIR_TTL, lease_seconds=self.LEASE)

    def _receiver(self, token):
        self._expire()
        binding = self.bindings.get(digest(token))
        if binding is None:
            raise HTTPException(403, 'invalid_receiver')
        return binding

    def _sender(self, token):
        self._expire()
        hashed = digest(token)
        binding = next((b for b in self.bindings.values() if b['sender'] == hashed), None)
        if binding is None:
            raise HTTPException(403, 'invalid_sender')
        return binding

    def exchange(self, code):
        with self.lock:
            self._expire()
            hashed = digest(code)
            binding = next((b for b in self.bindings.values() if b['code'] == hashed), None)
            if binding is None:
                raise HTTPException(403, 'invalid_pair_code')
            token = secrets.token_hex(32)
            binding.update(code=None, sender=digest(token))
            return dict(sender_token=token, expires_in=max(0,int(binding['expires']-self.clock())), lease_seconds=self.LEASE)

    def status(self, token):
        with self.lock:
            binding = self._sender(token)
            return dict(connected=self.clock() < binding['lease'], expires_in=max(0,int(binding['expires']-self.clock())))

    @staticmethod
    def _public(item):
        return {key:item[key] for key in ('request_id', 'status', 'error') if key in item}

    def _saved(self, draft_id, version, expected_hash):
        saved = self.read_draft(draft_id)
        if saved['version'] != version or saved['plan_hash'] != expected_hash:
            raise HTTPException(409, 'draft_changed')
        return saved

    def enqueue(self, body):
        with self.lock:
            binding = self._sender(body.sender_token)
            existing = binding['requests'].get(body.request_id)
            reference = (body.draft_id, body.version, body.expected_hash)
            if existing:
                if existing['reference'] != reference:
                    raise HTTPException(409, 'request_conflict')
                return self._public(existing)
            if self.clock() >= binding['lease']:
                raise HTTPException(409, 'relay_disconnected')
            if any(i['status'] in ('queued','dispatching') for i in binding['requests'].values()):
                raise HTTPException(409, 'queue_busy')
            if len(binding['requests']) >= 256:
                raise HTTPException(429, 'relay_capacity')
            self._saved(*reference)
            item = dict(request_id=body.request_id, reference=reference, status='queued', deadline=self.clock()+self.QUEUE_TTL)
            binding['requests'][body.request_id] = item
            return self._public(item)

    def result(self, token, request_id):
        with self.lock:
            item = self._sender(token)['requests'].get(request_id)
            if item is None:
                raise HTTPException(404, 'request_not_found')
            return self._public(item)

    def poll(self, token):
        with self.lock:
            binding = self._receiver(token)
            if self.clock() >= binding['lease']:
                for item in binding['requests'].values():
                    if item['status'] == 'queued':
                        item.update(status='expired', error='relay_disconnected')
            binding['lease'] = self.clock()+self.LEASE
            for item in binding['requests'].values():
                if item['status'] != 'queued':
                    continue
                try:
                    saved = self._saved(*item['reference'])
                except Exception:
                    item.update(status='failed', error='draft_changed')
                    continue
                draft_id, version, expected_hash = item['reference']
                item.update(status='dispatching', ack_deadline=self.clock()+self.ACK_TTL)
                message = ('请在当前会话继续完善这份研究方案。先读取最新持久化草稿，按题目和所选角色拟定或调整提纲。'
                    '角色影响重点，研究范围以用户要求为准。保留用户已确认的条目和手选的平台、深度、时间、地域。'
                    '信息够用就给出提纲，只有关键歧义才提问。版本变更时重新核对，不启动调研。\n'
                    +'草稿：'+draft_id+'\n版本：'+str(version)+'\n方案 hash：'+expected_hash+'\n研究问题：'+str(saved['plan']['query']))
                return dict(connected=True, request=dict(request_id=item['request_id'], draft_id=draft_id,
                    version=version, hash=expected_hash, message=message))
            return dict(connected=True, request=None)

    def ack(self, token, request_id, outcome):
        with self.lock:
            item = self._receiver(token)['requests'].get(request_id)
            if item is None:
                raise HTTPException(404, 'request_not_found')
            if item['status'] == 'dispatching':
                item['status'] = outcome
            return self._public(item)


def relay_router(read_draft):
    relay = HandoffRelay(read_draft)
    router = APIRouter(prefix='/api/native/relay')

    @router.post('/create')
    def create(body: RelayInput):
        return relay.create()

    @router.post('/exchange')
    def exchange(body: Exchange):
        return relay.exchange(body.code)

    @router.post('/status')
    def status(body: Sender):
        return relay.status(body.sender_token)

    @router.post('/enqueue')
    def enqueue(body: Enqueue):
        return relay.enqueue(body)

    @router.post('/result')
    def result(body: Result):
        return relay.result(body.sender_token, body.request_id)

    @router.post('/poll')
    def poll(body: Receiver):
        return relay.poll(body.receiver_token)

    @router.post('/ack')
    def ack(body: Ack):
        return relay.ack(body.receiver_token, body.request_id, body.outcome)

    return router
