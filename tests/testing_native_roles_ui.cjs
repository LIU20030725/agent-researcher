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
    const dialog = page.getByRole('dialog', {name: '角色修订预览'});
    await role.waitFor();
    assert.equal(await role.inputValue(), 'general');
    assert((await role.boundingBox()).y < (await page.getByText('深度', {exact: true}).boundingBox()).y);

    await role.selectOption('rd');
    await dialog.getByRole('heading', {name: '提纲差异'}).waitFor();
    await dialog.getByText('技术路线与可比工况', {exact: true}).waitFor();
    await dialog.getByRole('button', {name: '取消'}).click();
    assert.equal(await role.inputValue(), 'general');
    assert.equal((await read()).version, draft.version);

    await role.selectOption('procurement');
    await dialog.getByText('替换适配、迁移与验收', {exact: true}).waitFor();
    await dialog.getByRole('checkbox', {name: '样机验收与二供'}).check();
    const proposeFocus = post('/role-preview');
    await dialog.getByRole('button', {name: '更新预览'}).click();
    await proposeFocus;
    const accepted = post('/role-apply');
    await dialog.getByRole('button', {name: '接受修订'}).click();
    const revision = await (await accepted).json();
    await dialog.waitFor({state: 'hidden'});
    assert.equal(revision.version, draft.version + 1);
    assert.equal(revision.plan.research_role, 'procurement');
    assert.deepEqual(revision.plan.role_focus, ['样机验收与二供']);
    assert(revision.plan.sources.length);
    await page.getByRole('button', {name: '选择平台'}).click();
    const picker = page.getByRole('dialog', {name: '选择平台'});
    const clear = post('/update');
    await picker.getByRole('button', {name: '清空平台'}).click();
    await picker.getByRole('button', {name: '完成选择'}).click();
    assert((await (await clear).json()).role_source_preferences.explicit_empty);

    await page.setViewportSize({width: 390, height: 760});
    await role.selectOption('patent');
    await dialog.getByText('你已明确清空平台。').waitFor();
    assert.equal(await dialog.getByRole('textbox', {name: /其他关注/}).inputValue(), '样机验收与二供');
    await dialog.getByText('平台准备与资料缺口', {exact: true}).click();
    await dialog.getByText('WIPO PATENTSCOPE', {exact: true}).waitFor();
    const rect = await dialog.getByRole('button', {name: '接受修订'}).boundingBox();
    assert(rect && rect.y >= 0 && rect.y + rect.height <= 760);
    const patentSaved = post('/role-apply');
    await dialog.getByRole('button', {name: '接受修订'}).click();
    const patent = await (await patentSaved).json();
    assert.deepEqual(patent.plan.sources, []);
    assert.equal(patent.plan.research_role, 'patent');
    assert.deepEqual(patent.plan.role_focus, ['样机验收与二供']);
    assert.equal(patent.launch, null);
    await page.reload();
    await page.getByText('已清空平台', {exact: true}).waitFor();
    assert.equal(await role.inputValue(), 'patent');
    assert(!writes.some(path => /\/(start|turns|probe|search)$/.test(path)));
    assert.deepEqual(external, []);
    assert.deepEqual(errors, []);
    console.log(JSON.stringify({desktop: 'started at new research, role cancel and focus acceptance',
      narrow: '390px pinned acceptance, patent preparation, empty persistence', writes, external, errors}));
  } finally {await browser.close();}
}

verify().catch(error => {console.error(error); process.exitCode = 1;});
