const assert = require('node:assert/strict');
const {chromium} = require(process.env.RESEARCH_TEST_PLAYWRIGHT || 'playwright');

const base = process.env.RESEARCH_UX_TEST_URL || 'http://127.0.0.1:3185';
assert.equal(new URL(base).origin, base);
assert.equal(new URL(base).hostname, '127.0.0.1');

const draftId = '1'.repeat(32);
const taskId = '2'.repeat(32);
const priorId = '3'.repeat(32);
const legacyId = '4'.repeat(32);
const blockedId = '5'.repeat(32);
const emptyId = '6'.repeat(32);
const planHash = 'a'.repeat(64);
const platform = (id, label, state, extra = {}) => ({
  id, label, category: '离线平台', state, implemented: true, verified: false,
  capabilities: {}, content_scope: '离线样例材料', note: '由本机配置维护。', ...extra,
});
const platforms = [
  platform('web', '公开网页', 'ready_unverified'),
  platform('youtube', 'YouTube', 'unconfigured', {authorization_state: 'missing'}),
  platform('arxiv', 'arXiv', 'ready_unverified'),
  platform('product_docs', '产品文档', 'unconfigured', {explicit_domains_required: true}),
  platform('wipo', 'WIPO PATENTSCOPE', 'unconfigured', {manual_import_implemented: true}),
  platform('github', 'GitHub', 'ready_unverified'),
  platform('openalex', 'OpenAlex', 'ready_unverified'),
];
const fixturePlan = {
  query: '离线覆盖样例', purpose: '查验报告来源范围', outline: ['证据概况', '进一步查证'],
  sources: ['web', 'youtube', 'arxiv', 'product_docs', 'wipo'],
  source_domains: {}, report_type: 'research_report', language: 'zh-CN', max_results: 4,
  region: '全球', date_from: null, date_to: null, hard_conditions: [], exclusions: [],
};
const draft = {
  draft_id: draftId, version: 1, plan: structuredClone(fixturePlan), plan_hash: planHash,
  manual_fields: [], ready: true, missing_fields: [], launch: null,
};
const source = (platform, name) => ({
  platform, title: name, url: 'https://example.invalid/' + platform, content: '离线证据',
  read_depth: 'abstract',
});
const web = source('web', '页面 A');
const arxiv = source('arxiv', '论文 B');
const github = source('github', '已沿用的代码库');
const report = [
  '# 离线覆盖样例', '## 证据概况', '正文引用 [页面 A](' + web.url + ')。',
  '## 进一步查证', '待核对。\n\n'.repeat(120),
  '## 参考资料', '[论文 B](' + arxiv.url + ')',
].join('\n\n');
const task = {
  task_id: taskId, plan_hash: planHash, plan: fixturePlan, status: 'completed',
  model: 'fixture', provider: 'codex', model_calls: 0, source_calls: 0, report,
  sources: [web, arxiv, github],
  events: [
    {event: 'source_started', platform: 'web', operation: 'search'},
    {event: 'search_completed', platform: 'web', count: 1, candidate_count: 2, adopted_count: 1},
    {event: 'search_completed', platform: 'arxiv', count: 1},
    {event: 'source_started', platform: 'wipo', operation: 'read'},
    {event: 'platform_status', platform: 'youtube', state: 'unconfigured'},
    {event: 'shared_evidence_selected', selection_mode: 'explicit_saved_evidence', source_inventory: [
      {url: github.url, context_retained_bytes: 15}, {url: arxiv.url, context_retained_bytes: 0},
    ]},
    {event: 'report', quality: {status: 'needs_revision', issues: []}},
  ].map((event, index) => ({...event, sequence: index + 1})),
};

async function main() {
  const browser = await chromium.launch({
    executablePath: process.env.RESEARCH_TEST_BROWSER || undefined,
    args: ['--disable-background-networking'],
  });
  const external = [], errors = [], writes = [], failures = [];
  let badInventory = false, inventoryReads = 0;
  async function open(viewport) {
    const context = await browser.newContext({viewport, reducedMotion: 'reduce', serviceWorkers: 'block'});
    const page = await context.newPage();
    page.setDefaultTimeout(4500);
    page.setDefaultNavigationTimeout(25000);
    page.on('pageerror', error => errors.push(error.message));
    await context.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== base) {external.push(url.origin); return route.abort();}
      if (!url.pathname.startsWith('/api/local/')) return route.continue();
      const path = url.pathname.slice('/api/local'.length);
      const method = request.method();
      if (method !== 'GET') writes.push({path, method});
      const reply = (json, status = 200) => route.fulfill({json, status});
      if (path === '/api/native/platforms') {
        inventoryReads++;
        return badInventory ? reply({}, 503) : reply({platforms, network_checked: false, checked_at: ''});
      }
      if (path === '/api/native/drafts/' + draftId && method === 'GET') return reply(draft);
      if (path.endsWith('/turns') && method === 'GET') return reply({turns: []});
      if (path === '/api/native/drafts/' + blockedId) return reply({...draft, draft_id: blockedId, plan: {...draft.plan, sources: ['youtube']}});
      if (path === '/api/native/drafts/' + emptyId) return reply({...draft, draft_id: emptyId, plan: {...draft.plan, sources: []}, manual_fields: ['sources']});
      if (path === '/api/native/drafts/' + draftId + '/update' && method === 'POST') {
        const {patch, expected_version, actor} = request.postDataJSON();
        assert.equal(expected_version, draft.version);
        assert.equal(actor, 'user');
        Object.assign(draft.plan, patch);
        draft.manual_fields = [...new Set([...draft.manual_fields, ...Object.keys(patch)])];
        draft.version++;
        return reply(draft);
      }
      if (path === '/api/native/tasks/' + taskId) return reply(task);
      if (path === '/api/native/tasks/' + legacyId) return reply({...task, task_id: legacyId, events: [{event: 'report', sequence: 1}]});
      if (path === '/api/native/tasks/' + priorId) return reply({...task, task_id: priorId, report: '', status: 'failed', sources: [], events: [
        {event: 'failed', sequence: 1, error_code: 'report_missing_core_answer'},
      ]});
      if (path.endsWith('/images')) return reply({candidates: [], requests: []});
      if (path.endsWith('/visuals')) return reply({}, 404);
      if (path === '/api/codex/status') return reply({authenticated: true, auth_mode: 'chatgpt', models: [{id:'fixture', display_name:'Fixture'}]});
      return reply({});
    });
    return page;
  }
  async function check(name, run) {
    try {await run(); console.log('PASS ' + name);}
    catch (error) {failures.push(name); console.error('FAIL ' + name + '\n' + error.stack);}
  }
  try {
    await check('计划预览区显示选择和授权，本机状态刷新失败时保留选择', async () => {
      const page = await open({width: 1240, height: 900});
      try {
        await page.goto(base + '/native/drafts/' + draftId);
        const readiness = page.getByRole('list', {name: '已选平台及接入状态'});
        await readiness.getByText('缺少授权配置').waitFor();
        await readiness.getByText('待填写官网域名').waitFor();
        assert.equal(await readiness.locator('li').count(), 5);
        await page.getByRole('button', {name: '继续（有平台未就绪）', exact: true}).waitFor();
        await page.getByRole('button', {name: '选择平台', exact: true}).click();
        const dialog = page.getByRole('dialog', {name: '选择平台'});
        await dialog.getByRole('button', {name: '未选 2', exact: true}).click();
        assert.equal(await dialog.getByRole('checkbox').count(), 2);
        assert.equal(await dialog.getByRole('checkbox', {name: 'GitHub'}).isChecked(), false);
        await dialog.getByRole('button', {name: '已选 5', exact: true}).click();
        await dialog.getByRole('checkbox', {name: 'YouTube'}).waitFor();
        assert.equal(await dialog.getByRole('checkbox', {name: 'YouTube'}).isChecked(), true);
        const before = inventoryReads;
        badInventory = true;
        await dialog.getByRole('button', {name: '刷新接入状态'}).click();
        await dialog.getByRole('alert').getByText(/当前显示上次读取的状态/).waitFor();
        assert.equal(inventoryReads, before + 1);
        assert.equal(await dialog.getByRole('checkbox', {name: 'YouTube'}).isChecked(), true);
        badInventory = false;
        await dialog.getByRole('button', {name: '刷新接入状态'}).click();
        await dialog.getByRole('alert').waitFor({state: 'hidden'});
        await page.keyboard.press('Escape');
        await dialog.waitFor({state: 'hidden'});
        assert.equal(await page.evaluate(() => document.activeElement.textContent), '选择平台');
      } finally {badInventory = false; await page.context().close();}
    });
    await check('仅有未就绪平台或明确清空时阻止首次确认，已确认请求可重试', async () => {
      const page = await open({width: 1240, height: 900});
      try {
        await page.goto(base + '/native/drafts/' + blockedId);
        await page.getByText(/所选平台均未就绪/).waitFor();
        assert.equal(await page.getByRole('button', {name: '确认开始', exact: true}).isDisabled(), true);
        await page.evaluate(({blockedId, planHash}) => {
          localStorage.setItem('native-draft-launch:' + blockedId + ':1:' + planHash, JSON.stringify({
            expected_version: 1, expected_hash: planHash, idempotency_key: 'a'.repeat(32), model: 'fixture', provider: 'codex', confirmed: true,
          }));
        }, {blockedId, planHash});
        await page.reload();
        const retry = page.getByRole('button', {name: '重试原确认请求', exact: true});
        await retry.waitFor();
        assert.equal(await retry.isEnabled(), true);
        await page.goto(base + '/native/drafts/' + emptyId);
        await page.getByText('未选择在线检索平台', {exact: true}).waitFor();
        assert.equal(await page.getByRole('button', {name: '确认开始', exact: true}).isDisabled(), true);
      } finally {await page.context().close();}
    });
    await check('窄屏可填写域名并从接入帮助前往真实专利导入', async () => {
      const page = await open({width: 390, height: 750});
      try {
        await page.goto(base + '/native/drafts/' + draftId);
        await page.getByRole('button', {name: '选择平台', exact: true}).click();
        const dialog = page.getByRole('dialog', {name: '选择平台'});
        const input = dialog.getByRole('textbox', {name: /产品文档 · 指定官网域名/});
        await input.fill('docs.example.invalid');
        await dialog.getByText('已指定域名，连通待验证', {exact:true}).waitFor();
        await page.waitForFunction(() => document.body.innerText.includes('已保存 · 版本 2'));
        assert.deepEqual(draft.plan.source_domains, {product_docs: ['docs.example.invalid']});
        const wipo = dialog.getByRole('listitem').filter({has: page.getByRole('checkbox', {name: 'WIPO PATENTSCOPE'})});
        await wipo.getByText('内容范围与接入帮助', {exact: true}).click();
        await wipo.getByRole('button', {name: '打开专利页面导入'}).click();
        await dialog.waitFor({state: 'hidden'});
        await page.getByRole('textbox', {name: '官方专利记录 URL'}).waitFor();
        assert.match(await page.evaluate(() => document.activeElement.textContent), /用户提供的专利页面/);
        assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
      } finally {await page.context().close();}
    });
    await check('报告快捷入口区分正文引用、已检索、单纯读及未选平台', async () => {
      const page = await open({width: 1240, height: 900});
      try {
        await page.goto(base + '/native?task_id=' + taskId);
        await page.getByText(/报告需要复核/).waitFor();
        await page.getByRole('button', {name: '来源覆盖', exact: true}).press('Enter');
        const details = page.locator('#native-report-coverage');
        assert.equal(await details.evaluate(element => element.open), true);
        assert.match(await page.evaluate(() => document.activeElement.textContent), /来源覆盖/);
        const text = label => details.getByRole('listitem').filter({has: page.getByText(label, {exact: true})}).textContent();
        assert.match(await text('公开网页'), /正文引用 1 条/);
        assert.match(await text('公开网页'), /候选 2 条 · 新增或升级证据 1 条/);
        assert.match(await text('arXiv'), /有已完成的检索.*正文引用 0 条/);
        assert.match(await text('GitHub'), /方案未选.*写作上下文记录 1 条/);
        assert.match(await text('WIPO PATENTSCOPE'), /未记录平台检索/);
        assert.match(await text('YouTube'), /未配置.*正文引用 0 条/);
        await details.getByText('未选且未见执行记录 · 1 个平台').click();
        assert.equal(await details.getByLabel('当前目录中的未选平台').textContent(), 'OpenAlex');
        await page.goto(base + '/native?task_id=' + priorId);
        await page.getByRole('alert').getByText('报告缺少对核心问题的回答，未保存为完整报告', {exact: true}).waitFor();
        await page.getByRole('button', {name: '来源覆盖', exact: true}).click();
        assert.match(await details.getByRole('listitem').filter({hasText: 'arXiv'}).textContent(), /正文引用未记录/);
        await page.goto(base + '/native?task_id=' + legacyId);
        await page.getByRole('button', {name: '来源覆盖', exact: true}).waitFor();
        assert.equal(await page.getByText(/报告需要复核/).count(), 0);
      } finally {await page.context().close();}
    });
    await check('窄屏键盘从章节图定位到正文标题和滚动区', async () => {
      const page = await open({width: 390, height: 750});
      try {
        await page.goto(base + '/native?task_id=' + taskId);
        const map = page.getByRole('region', {name: /报告章节树/});
        await map.getByRole('button', {name: /进一步查证/}).press('Enter');
        const reader = page.getByRole('region', {name: '报告正文', exact: true});
        await reader.waitFor();
        await page.waitForFunction(() => document.activeElement?.matches('article h2') && document.activeElement.textContent.includes('进一步查证')).catch(async error => {
          const focus = await page.evaluate(() => document.activeElement.tagName);
          throw new Error('章节标题未获得焦点。当前焦点元素 ' + focus, {cause: error});
        });
        assert.equal(await reader.getAttribute('tabindex'), '0');
        await reader.focus();
        const start = await reader.evaluate(node => node.scrollTop);
        await page.keyboard.press('PageDown');
        await page.waitForFunction(top => document.activeElement.scrollTop > top, start).catch(async error => {
          const viewport = await reader.evaluate(node => ({top: node.scrollTop, available: node.scrollHeight - node.clientHeight}));
          throw new Error('PageDown 未推进正文滚动。' + JSON.stringify({start, ...viewport}), {cause: error});
        });
      } finally {await page.context().close();}
    });
    await check('所有接口请求进入本地桩，只有用户触发的方案保存写入', async () => {
      assert.deepEqual(external, []);
      assert.deepEqual(errors, []);
      assert.deepEqual(writes, [{method: 'POST', path: '/api/native/drafts/' + draftId + '/update'}]);
    });
  } finally {await browser.close();}
  if (failures.length) process.exitCode = 1;
}

main().catch(error => {console.error(error); process.exitCode = 1;});
