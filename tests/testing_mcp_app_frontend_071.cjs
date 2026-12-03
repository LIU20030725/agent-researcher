// Independent behavior checks of the actual MCP App bridge in a synthetic host.
// This is not a browser or real Codex delivery test.
const fs = require('fs');
const vm = require('vm');
const assert = require('assert');
const ts = require('../frontend/node_modules/typescript');

const reference = {draft_id: 'c'.repeat(32), version: 32, expected_hash: 'a'.repeat(64)};
const compile = path => ts.transpileModule(fs.readFileSync(path, 'utf8'), {
  compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, jsx: ts.JsxEmit.React}
}).outputText;

function host(options = {}) {
  const sent = [], routes = [], handlers = new Set();
  let serial = 0, bridge;
  const window = {addEventListener: (name, handler) => {
    assert.equal(name, 'message'); handlers.add(handler);
  }};
  const react = {createElement: (tag, props, ...children) => ({tag, props, children})};
  const routerExports = {};
  vm.runInNewContext(compile('frontend/mcp-app/router.tsx'), {
    exports: routerExports, require: name => {
      assert.equal(name, 'react');
      return {default: react, useSyncExternalStore: (_subscribe, snapshot) => snapshot()};
    }, window, URL, URLSearchParams, Set, Error
  });
  const parent = {postMessage(message, target) {
    sent.push({message, target});
    if (!message.id || !message.method) return;
    queueMicrotask(() => {
      let result;
      if (message.method === 'ui/initialize') result = {
        hostCapabilities: {serverTools: {}, message: {text: {}}},
        hostInfo: {name: 'isolated-host'}, protocolVersion: '2026-01-26'
      };
      else if (message.method === 'tools/call') {
        const name = message.params.name;
        if (name === 'prepare_research_handoff') {
          options.beforePrepare?.(bridge);
          result = {structuredContent: options.saved || {
            draft_id: reference.draft_id, version: reference.version,
            hash: reference.expected_hash, message: '只继续完善研究方案，保持调研待确认。'
          }};
        } else if (name === 'research_ui_request' || name === 'research_ui_read') {
          result = {structuredContent: options.apiResponse || {
            status: 200, content_type: 'application/json', body: {nodes: []}
          }};
        } else throw Error('unexpected tool ' + name);
      } else if (message.method === 'ui/message') result = options.messageResult ?? {};
      else throw Error('unexpected host method ' + message.method);
      for (const handler of handlers) handler({source: parent, origin: 'https://host.invalid',
        data: {jsonrpc: '2.0', id: message.id, result}});
    });
  }};
  window.parent = parent;
  const exports = {};
  const context = {exports, require: name => {
    if (name === './router') return {setRoute: route => {routes.push(route); routerExports.setRoute(route);}};
    throw Error('unexpected import ' + name);
  }, window, crypto: {randomUUID: () => 'rpc-' + ++serial}, URL, Response, Uint8Array,
    DOMException, atob, setTimeout, clearTimeout, queueMicrotask,
    Map, Set, Error, Number, JSON};
  vm.runInNewContext(compile('frontend/mcp-app/bridge.ts'), context);
  bridge = new exports.ResearchAppBridge();
  window.agentResearcherHostApp = bridge;
  return {bridge, sent, routes, router: routerExports, deliver(data, origin = 'https://host.invalid', source = parent) {
    for (const handler of handlers) handler({data, origin, source});
  }};
}

async function run() {
  let count = 0;
  async function test(name, fn) {await fn(); count++; console.log('PASS ' + name);}
  const available = {...reference, available: true};

  await test('handshake connects without network or research dispatch', async () => {
    const h = host(); await h.bridge.connect();
    assert.equal(h.bridge.snapshot().connected, true);
    assert.deepEqual(h.sent.map(x => x.message.method), ['ui/initialize', 'ui/notifications/initialized']);
  });
  await test('single-view navigation retains host and clears stale draft readiness', async () => {
    const h = host(); await h.bridge.connect(); h.bridge.setDraftState(available);
    h.bridge.navigate('/native/projects/' + 'b'.repeat(32));
    assert.equal(h.bridge.snapshot().connected, true);
    assert.deepEqual(h.routes, ['/native/projects/' + 'b'.repeat(32)]);
    await assert.rejects(h.bridge.sendDraft(reference), /保存/);
    assert.equal(h.sent.filter(x => x.message.method === 'ui/message').length, 0);
  });
  await test('empty-outline saved draft can send after CAS and actual host acknowledgement', async () => {
    const h = host(); await h.bridge.connect(); h.bridge.setDraftState(available);
    await h.bridge.sendDraft(reference);
    const calls = h.sent.filter(x => x.message.id).map(x => x.message);
    assert.equal(calls[1].params.name, 'prepare_research_handoff');
    assert.deepEqual(JSON.parse(JSON.stringify(calls[1].params.arguments)), reference);
    assert.equal(calls[2].method, 'ui/message');
    assert.equal(calls[2].params.role, 'user');
    assert.equal(calls[2].params.content[0].text, '只继续完善研究方案，保持调研待确认。');
    assert.equal(h.sent.filter(x => x.message.method === 'ui/message').length, 1);
  });
  await test('same-view duplicate clicks send one message', async () => {
    const h = host(); await h.bridge.connect(); h.bridge.setDraftState(available);
    const results = await Promise.allSettled([h.bridge.sendDraft(reference), h.bridge.sendDraft(reference)]);
    assert.equal(results.filter(x => x.status === 'fulfilled').length, 1);
    assert.equal(h.sent.filter(x => x.message.method === 'ui/message').length, 1);
    await assert.rejects(h.bridge.sendDraft(reference), /已发送/);
  });
  await test('new view has separate conversation receipts', async () => {
    const first = host(), second = host();
    for (const h of [first, second]) {
      await h.bridge.connect(); h.bridge.setDraftState(available); await h.bridge.sendDraft(reference);
      assert.equal(h.sent.filter(x => x.message.method === 'ui/message').length, 1);
    }
  });
  await test('stale CAS response prevents message dispatch', async () => {
    const h = host({saved: {draft_id: reference.draft_id, version: 33, hash: reference.expected_hash, message: 'stale'}});
    await h.bridge.connect(); h.bridge.setDraftState(available);
    await assert.rejects(h.bridge.sendDraft(reference), /变更/);
    assert.equal(h.sent.filter(x => x.message.method === 'ui/message').length, 0);
  });
  await test('draft navigation during prepare prevents late message', async () => {
    const h = host({beforePrepare: bridge => bridge.navigate('/native/projects')});
    await h.bridge.connect(); h.bridge.setDraftState(available);
    await assert.rejects(h.bridge.sendDraft(reference), /变更/);
    assert.equal(h.sent.filter(x => x.message.method === 'ui/message').length, 0);
  });
  await test('actual Link shim navigation invalidates prepared draft synchronously', async () => {
    let h;
    h = host({beforePrepare: () => {
      const link = h.router.default({href: '/native/projects'});
      const event = {button: 0, defaultPrevented: false, preventDefault() {this.defaultPrevented = true;}};
      link.props.onClick(event);
      assert.equal(event.defaultPrevented, true);
      assert.equal(h.router.currentRoute(), '/native/projects');
    }});
    await h.bridge.connect(); h.bridge.setDraftState(available);
    await assert.rejects(h.bridge.sendDraft(reference), /变更/);
    assert.equal(h.sent.filter(x => x.message.method === 'ui/message').length, 0);
  });
  await test('internal report routes retain view and reject external navigation', async () => {
    const h = host(); await h.bridge.connect();
    h.bridge.navigate('/native?task_id=' + 'd'.repeat(32) + '&root_id=' + 'e'.repeat(32));
    assert.equal(h.router.usePathname(), '/native');
    assert.equal(h.router.useSearchParams().get('task_id'), 'd'.repeat(32));
    assert.equal(h.bridge.snapshot().connected, true);
    assert.throws(() => h.bridge.navigate('http://127.0.0.1:3100/native/projects'), /地址/);
    assert.throws(() => h.bridge.navigate('/settings'), /地址/);
  });
  await test('host rejection is not success and cannot be replayed in same view', async () => {
    const h = host({messageResult: {isError: true}});
    await h.bridge.connect(); h.bridge.setDraftState(available);
    await assert.rejects(h.bridge.sendDraft(reference), /未接受/);
    await assert.rejects(h.bridge.sendDraft(reference), /待核对/);
    assert.equal(h.sent.filter(x => x.message.method === 'ui/message').length, 1);
  });
  await test('PDF download decodes more than 32 MiB in the host bridge', async () => {
    const pdf = Buffer.alloc(33 * 1024 * 1024, 42);
    pdf.write('%PDF-');
    const h = host({apiResponse: {status: 200, content_type: 'application/pdf', encoding: 'base64', body: pdf.toString('base64')}});
    await h.bridge.connect();
    const result = await h.bridge.request('/api/local/api/native/tasks/' + reference.draft_id + '/pdf', {
      method: 'POST', body: JSON.stringify({expected_report_hash: reference.expected_hash})
    });
    assert.equal(result.headers.get('Content-Type'), 'application/pdf');
    assert.ok(Buffer.from(await result.arrayBuffer()).equals(pdf));
  });
  await test('tools transport preserves API body and status without raw fetch', async () => {
    const h = host({apiResponse: {status: 409, content_type: 'application/json', body: {detail: 'draft_changed'}}});
    await h.bridge.connect();
    const options = {sources: ['arxiv', 'cnki', 'bilibili'], report_type: 'deep',
      date_from: '2021-11-27', date_to: '2026-11-27', region: ''};
    const response = await h.bridge.request('/api/local/api/native/drafts/' + reference.draft_id + '/update',
      {method: 'POST', body: JSON.stringify(options)});
    assert.equal(response.status, 409);
    assert.deepEqual(await response.json(), {detail: 'draft_changed'});
    const request = h.sent.find(x => x.message.params?.name === 'research_ui_request').message.params.arguments;
    assert.deepEqual(JSON.parse(JSON.stringify(request.body)), options);
    assert.equal(request.path, '/api/native/drafts/' + reference.draft_id + '/update');
    await assert.rejects(h.bridge.request('https://example.com/api/local/api/native/library'), /地址/);
    await assert.rejects(h.bridge.request('/api/local/api/native/library', {method: 'DELETE'}), /方法/);
  });
  await test('teardown disconnects and foreign parent messages cannot route', async () => {
    const h = host(); await h.bridge.connect();
    h.deliver({jsonrpc: '2.0', method: 'ui/notifications/tool-result', params: {structuredContent: {home: true}}}, 'https://wrong.invalid');
    assert.equal(h.routes.length, 0);
    h.deliver({jsonrpc: '2.0', method: 'ui/resource-teardown', id: 'tear', params: {}});
    assert.equal(h.bridge.snapshot().connected, false);
    await assert.rejects(h.bridge.request('/api/local/api/native/library'), /关闭/);
  });
  console.log(count + ' offline MCP App bridge cases passed');
}
run().catch(error => {console.error(error); process.exitCode = 1;});
