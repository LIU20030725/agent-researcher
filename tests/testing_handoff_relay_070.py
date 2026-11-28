"""Independent, offline capability/at-most-once tests for the handoff relay."""
import copy
import socket
import unittest
from unittest.mock import patch

from fastapi import HTTPException
from pydantic import ValidationError
from research_service.native_handoff_relay import HandoffRelay, Enqueue, Ack, Exchange


class Clock:
    def __init__(self): self.now = 1000.0
    def __call__(self): return self.now
    def advance(self, seconds): self.now += seconds


class RelayTests(unittest.TestCase):
    def setUp(self):
        self.network = [patch.object(socket, 'socket', side_effect=AssertionError('network forbidden')),
                        patch.object(socket, 'getaddrinfo', side_effect=AssertionError('DNS forbidden'))]
        for guard in self.network:
            guard.start()
            self.addCleanup(guard.stop)
        self.clock = Clock()
        self.saved = {'version': 3, 'plan_hash': 'a'*64, 'plan': {'query': '隔离关节电机测试'}}
        self.reads = []
        def read(draft_id):
            self.reads.append(draft_id)
            return copy.deepcopy(self.saved)
        self.relay = HandoffRelay(read, self.clock)
        self.binding = self.relay.create()
        self.receiver = self.binding['receiver_token']
        self.sender = self.relay.exchange(self.binding['code'])['sender_token']

    def assertHttp(self, code, action):
        with self.assertRaises(HTTPException) as caught: action()
        self.assertEqual(code, caught.exception.status_code)

    def body(self, request_id='b'*32, **changes):
        values = dict(sender_token=self.sender, request_id=request_id, draft_id='c'*32,
                      version=3, expected_hash='a'*64)
        values.update(changes)
        return Enqueue(**values)

    def queued(self):
        self.relay.poll(self.receiver)
        self.assertEqual('queued', self.relay.enqueue(self.body())['status'])

    def test_pair_code_single_use_and_expiry(self):
        self.assertHttp(403, lambda: self.relay.exchange(self.binding['code']))
        other = self.relay.create()
        self.clock.advance(self.relay.PAIR_TTL)
        self.assertHttp(403, lambda: self.relay.exchange(other['code']))

    def test_sender_receiver_capabilities_separate(self):
        self.assertHttp(403, lambda: self.relay.poll(self.sender))
        self.assertHttp(403, lambda: self.relay.status(self.receiver))
        self.assertHttp(403, lambda: self.relay.ack(self.sender, 'b'*32, 'received'))
        self.assertFalse(self.relay.status(self.sender)['connected'])
        self.assertEqual([], self.reads)

    def test_binding_scope_and_public_response(self):
        self.queued()
        other = self.relay.create()
        other_sender = self.relay.exchange(other['code'])['sender_token']
        self.assertIsNone(self.relay.poll(other['receiver_token'])['request'])
        self.assertHttp(404, lambda: self.relay.result(other_sender, 'b'*32))
        self.assertHttp(404, lambda: self.relay.ack(other['receiver_token'], 'b'*32, 'received'))
        public = self.relay.result(self.sender, 'b'*32)
        self.assertEqual({'request_id', 'status'}, set(public))

    def test_no_enqueue_when_disconnected(self):
        self.assertHttp(409, lambda: self.relay.enqueue(self.body()))
        self.relay.poll(self.receiver)
        self.clock.advance(self.relay.LEASE)
        self.assertFalse(self.relay.status(self.sender)['connected'])
        self.assertHttp(409, lambda: self.relay.enqueue(self.body()))
        self.assertEqual([], self.reads)

    def test_disconnected_queue_not_late_dispatched(self):
        self.queued()
        self.clock.advance(self.relay.LEASE + 1)
        self.assertIsNone(self.relay.poll(self.receiver)['request'])
        self.assertNotIn(self.relay.result(self.sender, 'b'*32)['status'], ('queued', 'dispatching', 'received'))

    def test_cas_at_enqueue_and_claim(self):
        self.relay.poll(self.receiver)
        self.assertHttp(409, lambda: self.relay.enqueue(self.body(version=2)))
        self.assertHttp(409, lambda: self.relay.enqueue(self.body(expected_hash='d'*64)))
        self.relay.enqueue(self.body())
        self.saved['version'] = 4
        self.assertIsNone(self.relay.poll(self.receiver)['request'])
        self.assertEqual('failed', self.relay.result(self.sender, 'b'*32)['status'])

    def test_request_id_idempotent_and_conflict(self):
        self.queued()
        count = len(self.reads)
        self.assertEqual('queued', self.relay.enqueue(self.body())['status'])
        self.assertEqual(count, len(self.reads))
        self.assertHttp(409, lambda: self.relay.enqueue(self.body(draft_id='d'*32)))
        self.assertHttp(409, lambda: self.relay.enqueue(self.body(request_id='e'*32)))
        first = self.relay.poll(self.receiver)['request']
        self.assertEqual('b'*32, first['request_id'])
        self.assertEqual('dispatching', self.relay.enqueue(self.body())['status'])
        self.assertIsNone(self.relay.poll(self.receiver)['request'])

    def test_claim_timeout_unknown_no_replay_or_late_upgrade(self):
        self.queued()
        self.assertIsNotNone(self.relay.poll(self.receiver)['request'])
        self.clock.advance(self.relay.ACK_TTL)
        self.assertEqual('unknown', self.relay.result(self.sender, 'b'*32)['status'])
        self.assertIsNone(self.relay.poll(self.receiver)['request'])
        self.assertEqual('unknown', self.relay.ack(self.receiver, 'b'*32, 'received')['status'])
        self.assertEqual('unknown', self.relay.enqueue(self.body())['status'])

    def test_failed_and_unknown_ack_never_success(self):
        for index, outcome in enumerate(('failed', 'unknown')):
            request_id = str(index)*32
            self.relay.poll(self.receiver)
            self.relay.enqueue(self.body(request_id=request_id))
            self.relay.poll(self.receiver)
            self.assertEqual(outcome, self.relay.ack(self.receiver, request_id, outcome)['status'])
            self.assertEqual(outcome, self.relay.ack(self.receiver, request_id, 'received')['status'])
            self.assertIsNone(self.relay.poll(self.receiver)['request'])

    def test_received_only_after_ack_and_bounded_message(self):
        self.queued()
        self.assertEqual('queued', self.relay.ack(self.receiver, 'b'*32, 'received')['status'])
        delivery = self.relay.poll(self.receiver)['request']
        self.assertEqual('dispatching', self.relay.result(self.sender, 'b'*32)['status'])
        self.assertIn('不启动调研', delivery['message'])
        self.assertIn('版本：3', delivery['message'])
        self.assertIn(self.saved['plan']['query'], delivery['message'])
        self.assertEqual('received', self.relay.ack(self.receiver, 'b'*32, 'received')['status'])
        self.assertIsNone(self.relay.poll(self.receiver)['request'])

    def test_binding_expiry_and_restart_disconnect(self):
        self.relay.poll(self.receiver)
        self.clock.advance(self.relay.TTL)
        self.assertHttp(403, lambda: self.relay.status(self.sender))
        self.assertHttp(403, lambda: self.relay.poll(self.receiver))
        fresh = HandoffRelay(lambda _: self.fail('must not read'), self.clock)
        self.assertHttp(403, lambda: fresh.status(self.sender))

    def test_schema_rejects_arbitrary_message_thread_and_bad_values(self):
        for changes in ({'message': 'arbitrary'}, {'thread_id': 'other'}, {'version': True},
                        {'version': '3'}, {'draft_id': '../x'}, {'expected_hash': 'bad'}):
            with self.assertRaises(ValidationError): self.body(**changes)
        with self.assertRaises(ValidationError):
            Ack(receiver_token=self.receiver, request_id='b'*32, outcome='success')
        with self.assertRaises(ValidationError): Exchange(code=self.binding['code'], extra='x')


class RelayApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_isolated_asgi_token_scope_schema_and_delivery(self):
        import httpx
        from fastapi import FastAPI
        from research_service.native_handoff_relay import relay_router
        reads = []
        def saved(draft_id):
            reads.append(draft_id)
            return {'version': 3, 'plan_hash': 'a'*64, 'plan': {'query': '隔离协议测试'}}
        app = FastAPI()
        app.include_router(relay_router(saved))
        with patch.object(socket.socket, 'connect', side_effect=AssertionError('network forbidden')), \
             patch.object(socket.socket, 'connect_ex', side_effect=AssertionError('network forbidden')), \
             patch.object(socket, 'getaddrinfo', side_effect=AssertionError('DNS forbidden')):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://isolated') as client:
                async def post(action, body, status=200):
                    response = await client.post('/api/native/relay/'+action, json=body)
                    self.assertEqual(status, response.status_code, response.text)
                    return response.json()
                paired = await post('create', {})
                await post('create', {'thread_id': 'forbidden'}, 422)
                receiver = paired['receiver_token']
                sender = (await post('exchange', {'code': paired['code']}))['sender_token']
                await post('exchange', {'code': paired['code']}, 403)
                await post('poll', {'receiver_token': sender}, 403)
                await post('status', {'sender_token': receiver}, 403)
                self.assertFalse((await post('status', {'sender_token': sender}))['connected'])
                await post('poll', {'receiver_token': receiver})
                body = dict(sender_token=sender, request_id='b'*32, draft_id='c'*32, version=3, expected_hash='a'*64)
                await post('enqueue', dict(body, message='arbitrary'), 422)
                await post('enqueue', dict(body, version=True), 422)
                await post('enqueue', dict(body, version=4), 409)
                self.assertEqual('queued', (await post('enqueue', body))['status'])
                self.assertEqual('queued', (await post('enqueue', body))['status'])
                delivery = (await post('poll', {'receiver_token': receiver}))['request']
                self.assertIn('不启动调研', delivery['message'])
                self.assertIsNone((await post('poll', {'receiver_token': receiver}))['request'])
                await post('ack', {'receiver_token': receiver, 'request_id': 'b'*32, 'outcome': 'success'}, 422)
                self.assertEqual('received', (await post('ack', {'receiver_token': receiver, 'request_id': 'b'*32, 'outcome': 'received'}))['status'])
                self.assertEqual('received', (await post('result', {'sender_token': sender, 'request_id': 'b'*32}))['status'])
                self.assertTrue(reads)


if __name__ == '__main__':
    unittest.main(verbosity=2)
