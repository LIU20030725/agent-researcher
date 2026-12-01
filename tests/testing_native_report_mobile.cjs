// Real Chrome at 390 px against an isolated frontend. All API responses are local fixtures.
const assert = require('node:assert/strict');
const {readFile} = require('node:fs/promises');
const {chromium} = require(process.env.REPORT_PLAYWRIGHT_CORE || 'playwright-core');
const origin = new URL(process.env.REPORT_UI_TEST_URL || 'http://127.0.0.1:3197').origin;
const taskId = 'a'.repeat(32);
const web = 'https://example.org/device';
const paper = 'https://example.org/paper';
const report = `# 设备选型

- **判断** 先做两周小范围试点。[现场记录](${web})
- **适用条件或缺口** 本次仅观察短期变化。
- **下一步** 按同一负荷复测。

## 比较

| 方案 | 上线投入 | 长期运维 | 告警覆盖 | 证据 |
| --- | --- | --- | --- | --- |
| 小范围试点 | 低 | 待核 | 现场验证 | [现场记录](${web}) |
| 正式推广 | 高 | 待核 | 未测 | 无 |

告警覆盖需现场验证。
`;
const query = '边缘自建与云托管怎么选？';
const quality = {status: 'needs_revision', requirement_coverage: [
  {kind: 'question', text: query, status: 'unsupported', reason: 'no_matching_passage', locations: []},
  {kind: 'requirement', text: '给出告警覆盖', status: 'partial', reason: 'incomplete_or_uncited',
    locations: [{heading_index: 1, heading: '比较', excerpt: '告警覆盖需现场验证。', source_urls: [web]}]},
]};
const task = {
  task_id: taskId, plan_hash: 'b'.repeat(64), created_at: '2026-12-01T06:00:00Z', status: 'completed',
  plan: {query, outline: ['比较'], sources: ['web', 'arxiv'], language: 'chinese', report_type: 'research_report'},
  report, model: 'fixture', sources: [
    {url: web, title: '现场原始记录', platform: 'web', read_depth: 'full_text', content: '试点负荷为 10 kW。'},
    {url: paper, title: '学术资料样本', platform: 'arxiv', read_depth: 'abstract', content: '仅记录摘要。'},
  ],
  events: [
    {event: 'source_candidate_rejected', platform: 'web', url: 'https://example.org/excluded', reason: 'outside_confirmed_platform_scope'},
    {event: 'search_completed', platform: 'web', count: 1, candidate_count: 2, adopted_count: 1, scope_rejected_count: 1},
    {event: 'search_completed', platform: 'arxiv', count: 1, candidate_count: 1, adopted_count: 1},
    {event: 'report', markdown: report, quality},
  ].map((event, index) => ({...event, sequence: index + 1})),
};

async function tableGeometry(page) {
  return page.locator('article .native-table-scroll').evaluate(element => {
    const firstCell = element.querySelector('tbody td');
    const lastCell = element.querySelector('tbody td:last-child');
    return {width: element.clientWidth, left: element.scrollLeft, max: element.scrollWidth - element.clientWidth,
      first: firstCell.getBoundingClientRect().left, last: lastCell.getBoundingClientRect().right,
      right: element.getBoundingClientRect().right, pageWidth: document.documentElement.scrollWidth};
  });
}

async function assertKeyboardTable(page) {
  const table = page.locator('article .native-table-scroll');
  await table.scrollIntoViewIfNeeded();
  assert(await page.locator('article .native-table-hint').isVisible());
  const before = await tableGeometry(page);
  assert(before.max > 100 && before.pageWidth === 390);
  await table.focus();
  await page.keyboard.press('ArrowRight');
  await page.waitForFunction(left => document.querySelector('article .native-table-scroll').scrollLeft > left, before.left);
  for (let i = 0; i < Math.ceil(before.max / 35) + 2; i++) await page.keyboard.press('ArrowRight');
  await page.waitForFunction(() => {
    const element = document.querySelector('article .native-table-scroll');
    return element.scrollLeft >= element.scrollWidth - element.clientWidth - 1;
  });
  const after = await tableGeometry(page);
  assert(Math.abs(after.first - before.first) <= 2, 'the row identifier stays at the left edge');
  assert(after.last <= after.right + 2, 'the final evidence column is reachable');
}

(async () => {
  const browser = await chromium.launch({headless: true, executablePath: process.env.REPORT_CHROME_PATH});
  try {
    const context = await browser.newContext({viewport: {width: 390, height: 844}, isMobile: true, hasTouch: true, reducedMotion: 'reduce'});
    const external = [];
    await context.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.origin !== origin) {external.push(url.origin); return route.abort();}
      const path = url.pathname;
      if (path === `/api/local/api/native/tasks/${taskId}`) return route.fulfill({json: task});
      if (path.endsWith('/platforms')) return route.fulfill({json: {platforms: [{id: 'web', label: '公开网页'}, {id: 'arxiv', label: 'arXiv'}]}});
      if (path.startsWith('/api/')) return route.fulfill({status: 404, json: {detail: 'Fixture has no other API responses'}});
      return route.continue();
    });
    const page = await context.newPage();
    const pageErrors = [];
    page.on('pageerror', error => pageErrors.push(error.message));
    await page.goto(`${origin}/native?task_id=${taskId}`);
    const coverage = page.locator('#native-report-coverage');
    await page.getByRole('button', {name: '来源覆盖', exact: true}).tap();
    assert.equal(await coverage.getAttribute('open'), '');
    assert.equal(await page.evaluate(() => document.activeElement.parentElement.id), 'native-report-coverage');
    const panelTop = await coverage.evaluate(node => node.getBoundingClientRect().top);
    assert(panelTop >= 0 && panelTop < 420, 'coverage opens in the mobile first screen');
    await coverage.getByText('现场原始记录 · 已引用', {exact: true}).tap();
    assert.equal(await coverage.getByRole('link', {name: web}).getAttribute('href'), web);
    assert(await coverage.getByText('已保存范围 · 正文', {exact: true}).isVisible());
    await coverage.getByText(/已排除的候选或资料/).tap();
    assert(await coverage.getByText('不在已确认平台范围内').isVisible());
    await coverage.getByText('学术资料样本 · 未引用', {exact: true}).tap();
    assert(await coverage.getByText(/未记录未引用的具体原因/).isVisible());
    await coverage.locator(':scope > summary').tap();

    const requirements = page.locator('details').filter({has: page.locator('summary').getByText(/研究要求覆盖/)});
    await page.getByText(/研究要求覆盖 · 2 项/).tap();
    assert(await requirements.getByText(/资料不足或缺少回答/).isVisible());
    assert(await requirements.getByText(/部分回答/).isVisible());
    await requirements.getByRole('button', {name: /比较/}).tap();
    await page.waitForFunction(() => document.activeElement.tagName === 'H2' && document.activeElement.textContent.includes('比较'));
    await assertKeyboardTable(page);

    await page.getByText('导出报告', {exact: true}).click();
    const [download] = await Promise.all([
      page.waitForEvent('download', {timeout: 12000}),
      page.getByRole('button', {name: '下载 HTML'}).click(),
    ]).catch(async error => {
      throw new Error([error.message, ...pageErrors, ...await page.getByRole('alert').allTextContents()].join('\n'));
    });
    assert.equal(download.suggestedFilename(), '设备选型-2026-12-01.html');
    const exported = await context.newPage();
    await exported.setContent(await readFile(await download.path(), 'utf8'));
    assert(await exported.getByText('报告需要复核。', {exact: true}).isVisible());
    await assertKeyboardTable(exported);

    await page.bringToFront();
    const table = page.locator('article .native-table-scroll');
    await table.scrollIntoViewIfNeeded();
    await table.evaluate(node => {node.scrollLeft = 0;});
    const box = await table.boundingBox();
    const cdp = await context.newCDPSession(page);
    const y = Math.min(800, box.y + 20);
    const x = box.x + box.width - 30;
    await cdp.send('Input.dispatchTouchEvent', {type: 'touchStart', touchPoints: [{x, y}]});
    for (let offset = 30; offset <= 150; offset += 30) {
      await cdp.send('Input.dispatchTouchEvent', {type: 'touchMove', touchPoints: [{x: x - offset, y}]});
    }
    await cdp.send('Input.dispatchTouchEvent', {type: 'touchEnd', touchPoints: []});
    await page.waitForFunction(() => document.querySelector('article .native-table-scroll').scrollLeft > 20);

    assert.deepEqual(external, []);
    console.log('390px Chrome: coverage focus and evidence, requirement heading navigation, touch and keyboard table, and HTML download verified.');
  } finally {await browser.close();}
})().catch(error => {console.error(error); process.exitCode = 1;});
