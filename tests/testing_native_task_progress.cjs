// Build with RESEARCH_UI_DIST_DIR=.next-progress-fallback, then run this test.
// Set the same RESEARCH_UI_DIST_DIR to test a different production build.
const assert = require('node:assert/strict');
const {spawn} = require('node:child_process');
const {mkdtemp, readFile, rm} = require('node:fs/promises');
const {createServer} = require('node:http');
const {tmpdir} = require('node:os');
const path = require('node:path');
const {DatabaseSync} = require('node:sqlite');
const {setTimeout: delay} = require('node:timers/promises');

const frontend = path.resolve(__dirname, '../frontend');
const distDir = process.env.RESEARCH_UI_DIST_DIR || '.next-progress-fallback';
const buildInstructions = `Build with RESEARCH_UI_DIST_DIR=${distDir} and npm run build --prefix frontend.`;
const id = 'a'.repeat(32);
const detail = '/api/local/api/native/tasks/' + id;
const privateValue = 'PRIVATE_SYNTHETIC_CONTENT';
const updatedAt = '2026-12-04T06:07:08.000Z';
const events = [
  {event: 'leaf_research_started', leaf_count: 2},
  {event: 'research_branch_added', origin: 'native_outline_leaf', branch_id: privateValue},
  {event: 'research_branch_progress', phase: 'no_evidence', branch_id: privateValue},
  {event: 'research_branch_progress', phase: 'completed', branch_id: privateValue},
  {event: privateValue, origin: privateValue, phase: privateValue},
  null,
];
const running = {
  task_id: id, status: 'running', updated_at: updatedAt, events: events.filter(Boolean), report: '',
  plan: {query: 'Fixture task', sources: [], outline: [], report_type: 'research_report'},
  sources: [],
};

async function listen(server) {
  await new Promise((resolve, reject) => server.listen(0, '127.0.0.1', resolve).once('error', reject));
  return server.address().port;
}

async function main() {
  const buildId = await readFile(path.join(frontend, distDir, 'BUILD_ID'), 'utf8').catch(error => {
    if (error.code !== 'ENOENT') throw error;
    return '';
  });
  assert.ok(buildId.trim(), `No production build in ${distDir}. ${buildInstructions}`);
  const dir = await mkdtemp(path.join(tmpdir(), 'research-progress-'));
  const dbPath = path.join(dir, 'isolated.sqlite3');
  let backendAvailable = false;
  const backend = createServer((req, res) => {
    const hasTask = req.url === '/api/native/tasks/' + id;
    res.writeHead(hasTask && backendAvailable ? 200 : 503, {'Content-Type': 'application/json'});
    res.end(JSON.stringify(hasTask && backendAvailable ? running : {detail: 'Fixture backend unavailable'}));
  });
  let next, browser;
  try {
    const db = new DatabaseSync(dbPath);
    db.exec('CREATE TABLE native_tasks (id TEXT PRIMARY KEY, data TEXT NOT NULL)');
    db.prepare('INSERT INTO native_tasks VALUES (?,?)').run(id, JSON.stringify({...running, events, report: privateValue}));
    db.close();
    const dbBefore = await readFile(dbPath);
    const backendPort = await listen(backend);
    const portScanner = createServer();
    const uiPort = await listen(portScanner);
    await new Promise(resolve => portScanner.close(resolve));
    const origin = 'http://127.0.0.1:' + uiPort;
    next = spawn(process.execPath, ['node_modules/next/dist/bin/next', 'start', '-H', '127.0.0.1', '-p', String(uiPort)], {
      cwd: frontend,
      env: {
        ...process.env,
        RESEARCH_UI_DIST_DIR: distDir,
        RESEARCH_UI_BACKEND: 'http://127.0.0.1:' + backendPort,
        RESEARCH_UI_PROGRESS_DB: dbPath,
      },
      stdio: ['ignore', 'inherit', 'inherit'],
    });
    let ready = false;
    for (let attempt = 0; attempt < 60 && next.exitCode === null; attempt++) {
      try {ready = (await fetch(origin + '/native')).ok;} catch {}
      if (ready) break;
      await delay(250);
    }
    assert.ok(ready, 'Fixture Next.js failed to start');
    assert.equal((await fetch(origin + detail)).status, 503);
    const saved = await fetch(origin + detail + '/saved-progress');
    assert.equal(saved.status, 200, `Saved-progress endpoint returned ${saved.status} in ${distDir}. ${buildInstructions}`);
    assert.equal(saved.headers.get('cache-control'), 'no-store');
    assert.deepEqual(await saved.json(), {
      status: 'running', phase: 1, followup: false, totalLeaves: 2, finishedLeaves: 1, updated_at: updatedAt,
    });
    assert.equal((await fetch(origin + detail + '/saved-progress', {method: 'POST'})).status, 405);
    assert.equal((await fetch(origin + detail + '/saved-progress', {headers: {origin: 'https://outside.invalid'}})).status, 403);
    assert.equal((await fetch(origin + detail.replace(id, 'b'.repeat(32)) + '/saved-progress')).status, 404);
    assert.deepEqual(await readFile(dbPath), dbBefore);

    if (process.env.REPORT_PLAYWRIGHT_CORE) {
      const {chromium} = require(process.env.REPORT_PLAYWRIGHT_CORE);
      browser = await chromium.launch({executablePath: process.env.REPORT_CHROME_EXE});
      const page = await browser.newPage();
      await page.goto(origin + '/native?task_id=' + id);
      await page.getByText('最近保存的进度', {exact: false}).waitFor();
      assert.equal(await page.getByText('首轮取证 1/2 个小节').count(), 1);
      assert.equal(await page.getByText(privateValue).count(), 0);
      backendAvailable = true;
      await page.getByRole('heading', {name: 'Fixture task'}).waitFor();
      assert.equal(await page.getByText('最近保存的进度', {exact: false}).count(), 0);
      assert.equal(await page.getByText('首轮取证 1/2 个小节').count(), 1);
    }
    console.log('Read-only saved task progress, origin, payload and recovery checks passed');
  } finally {
    await browser?.close();
    if (next?.exitCode === null) {
      const exited = new Promise(resolve => next.once('exit', resolve));
      next.kill();
      await exited;
    }
    backend.closeAllConnections();
    await new Promise(resolve => backend.close(resolve));
    await rm(dir, {force: true, recursive: true});
  }
}

main().catch(error => {console.error(error); process.exitCode = 1;});
