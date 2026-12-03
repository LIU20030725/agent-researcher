const assert = require('node:assert/strict');
const {chromium} = require(process.env.RESEARCH_TEST_PLAYWRIGHT || 'playwright');

const origin = process.env.RESEARCH_ROLE_TEST_URL || 'http://127.0.0.1:3193';
assert.equal(new URL(origin).origin, origin);
assert.equal(new URL(origin).hostname, '127.0.0.1');

async function verify() {
  const external = [], writes = [], errors = [];
  const browser = await chromium.launch({executablePath: process.env.RESEARCH_TEST_BROWSER || undefined,
    args: ['--disable-background-networking']});
  try {
    const context = await browser.newContext({viewport: {width: 1290, height: 820}, serviceWorkers: 'block'});
    await context.addInitScript(() => localStorage.setItem('native-entry-provider', 'api'));
    let creationResult;
    await context.route('**/*', async route => {
      const request = route.request();
      const url = new URL(request.url());
      if (url.origin !== origin) {external.push(url.origin); return route.abort();}
      if (url.pathname.endsWith('/browser-connection/warmup')) return route.fulfill({status: 202, json: {}});
      if (request.method() === 'POST') {
        writes.push(url.pathname);
        if (/\/(start|turns|probe|search)$/.test(url.pathname)) return route.abort();
        if (url.pathname === '/api/local/api/native/nodes') {
          const response = await route.fetch();
          creationResult = await response.json();
          return route.fulfill({response});
        }
      }
      return route.continue();
    });
    const page = await context.newPage();
    page.setDefaultTimeout(9000);
    page.on('pageerror', error => errors.push(error.message));
    const post = suffix => page.waitForResponse(response =>
      response.request().method() === 'POST' && new URL(response.url()).pathname.endsWith(suffix) && response.ok());
    await page.goto(origin + '/native/projects');
    await page.getByRole('button', {name: '＋ 新建研究'}).click();
    const creation = page.getByRole('dialog', {name: '新建研究'});
    await creation.getByRole('textbox', {name: '研究问题'}).fill('对比七轴机械臂的技术路线、工况与价格');
    const created = post('/api/native/nodes');
    await creation.getByRole('button', {name: '开始对话'}).click();
    await created;
    const {draft} = creationResult;
    const path = '/api/local/api/native/drafts/' + draft.draft_id;
    const read = async () => (await page.request.get(origin + path)).json();
    const role = page.getByRole('combobox', {name: '角色', exact: true});
    await role.waitFor();
    assert.equal(await role.inputValue(), 'general');
    assert((await role.boundingBox()).y < (await page.getByText('深度', {exact: true}).boundingBox()).y);

    const saved = post('/update');
    await role.selectOption('rd');
    const revision = await (await saved).json();
    assert.equal(revision.version, draft.version + 1);
    assert.equal(revision.plan.research_role, 'rd');
    assert.deepEqual(revision.plan.outline, []);
    assert.deepEqual(revision.plan.sources, draft.plan.sources);
    assert.equal(await page.getByRole('dialog', {name: '角色修订预览'}).count(), 0);
    assert.equal(await page.getByRole('button', {name: '本次关注'}).count(), 0);
    await page.getByRole('button', {name: '拟定提纲'}).waitFor();
    const initialOutline = ['候选方案清单', '人工要求的价格对照'];
    const savedOutline = await page.request.post(origin + path + '/update', {headers: {origin}, data: {
      expected_version: revision.version, expected_hash: revision.plan_hash,
      actor: 'agent', patch: {outline: initialOutline}
    }});
    assert(savedOutline.ok(), await savedOutline.text());
    await page.getByText('人工要求的价格对照', {exact: true}).waitFor();
    await page.getByRole('button', {name: '选择平台'}).click();
    const picker = page.getByRole('dialog', {name: '选择平台'});
    const clear = post('/update');
    await picker.getByRole('button', {name: '清空平台'}).click();
    await picker.getByRole('button', {name: '完成选择'}).click();
    assert((await (await clear).json()).role_source_preferences.explicit_empty);

    await page.setViewportSize({width: 390, height: 760});
    const patentSaved = post('/update');
    await role.selectOption('patent');
    const patent = await (await patentSaved).json();
    assert.deepEqual(patent.plan.sources, []);
    assert.equal(patent.plan.research_role, 'patent');
    assert.deepEqual(patent.plan.outline, initialOutline);
    assert(patent.role_review_pending);
    assert.equal(patent.launch, null);
    await page.reload();
    await page.getByText('已清空平台', {exact: true}).waitFor();
    assert.equal(await role.inputValue(), 'patent');
    await page.getByRole('button', {name: '按当前角色整理提纲'}).waitFor();
    assert.equal((await read()).role_review_pending, true);
    assert(!writes.some(path => /\/(role-preview|role-apply)$/.test(path)));
    assert(!writes.some(path => /\/(start|turns|probe|search)$/.test(path)));
    assert.deepEqual(external, []);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({desktop: 'new research and direct role save',
      narrow: '390px role switch, persistent outline and explicit empty platforms', writes, external, errors}));
  } finally {await browser.close();}
}

verify().catch(error => {console.error(error); process.exitCode = 1;});
