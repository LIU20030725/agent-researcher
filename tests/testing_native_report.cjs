// Real markdown renderer/export helper, local JSDOM only. No browser or server.
const fs = require('fs'), path = require('path'), vm = require('vm'), assert = require('assert');
const root = path.resolve(__dirname, '..'), modules = path.join(root, 'frontend/node_modules');
const ts = require(path.join(modules, 'typescript'));
const {JSDOM} = require(path.join(modules, 'jsdom'));
const dom = new JSDOM('<!doctype html>');
global.DOMParser = dom.window.DOMParser;
const cache = new Map();
function load(file) {
  if (!path.extname(file)) file += '.ts';
  if (cache.has(file)) return cache.get(file).exports;
  const module = {exports: {}}; cache.set(file, module);
  const source = fs.readFileSync(path.join(root, 'frontend', file), 'utf8');
  const code = ts.transpileModule(source, {fileName: file, compilerOptions: {module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020, esModuleInterop: true}}).outputText;
  const requireLocal = name => name.startsWith('@/') ? load(name.slice(2)) : name.startsWith('.') ? load(path.posix.join(path.posix.dirname(file), name)) : require(require.resolve(name, {paths: [modules]}));
  vm.runInThisContext('(function(require,module,exports){' + code + '\n})', {filename: file})(requireLocal, module, module.exports);
  return module.exports;
}

(async () => {
  const {renderNativeReport, standaloneNativeReport, sourceLookup, publicSourceUrl, nativeReportFilename} = load('lib/research/nativeReport.ts');
  const sources = [{url: 'https://example.org/original', aliases: ['https://example.org/alias'], observations: [{url: 'https://example.org/read-version'}],
    title: '<img src=x onerror=alert(1)> Original', platform: 'web', read_depth: 'partial_text', content: '</p><script>alert(1)</script> original evidence'},
    {url: 'javascript:alert(1)', title: '<script>bad</script>', content: '<iframe src="https://evil.invalid"></iframe>'}];
  const rendered = await renderNativeReport('# Root\n\n## Branch\n\n#### Deep\n\n### Sibling\n\n## Next\n\n[Known](https://example.org/alias#section) [Observed](https://example.org/read-version) [Unknown](https://unknown.example/)\n\n<script>alert(1)</script>\n<img src="https://evil.invalid/track" onerror="alert(1)">\n<iframe src="https://evil.invalid"></iframe>\n<a href="javascript:alert(1)" data-native-source="0">Forged</a>\n\n![Remote](https://evil.invalid/image.png)', sources);
  const document = new dom.window.DOMParser().parseFromString(rendered.html, 'text/html');
  assert.equal(document.querySelectorAll('script,img,iframe,object,embed,form').length, 0);
  assert.equal(document.querySelectorAll('[onclick],[onerror],[onload]').length, 0);
  const anchors = [...document.querySelectorAll('a')];
  assert.equal(anchors.find(a => a.textContent === 'Known').getAttribute('data-native-source'), '0');
  assert.equal(anchors.find(a => a.textContent === 'Observed').getAttribute('data-native-source'), '0');
  assert.equal(anchors.find(a => a.textContent === 'Unknown').hasAttribute('data-native-source'), false);
  assert.equal(anchors.find(a => a.textContent === 'Forged').hasAttribute('data-native-source'), false);
  assert(anchors.every(a => !/^javascript:/i.test(a.getAttribute('href') || '')));
  assert.deepEqual(rendered.headings.map(h => h.parent), [null, 'native-section-0', 'native-section-1', 'native-section-1', 'native-section-0']);
  assert.equal(sourceLookup(sources)('https://example.org/alias#part'), 0);
  assert.equal(sourceLookup(sources)('https://example.org/alias-unrelated'), undefined);
  assert.equal(publicSourceUrl('https://user:password@example.org/'), null);
  assert.equal(publicSourceUrl('data:text/html,<script>bad</script>'), null);
  const output = standaloneNativeReport('</title><script>evil</script>', rendered.html, rendered.headings, sources, {});
  const exported = new dom.window.DOMParser().parseFromString(output, 'text/html');
  assert.equal(exported.querySelectorAll('script,img,iframe,object,embed,base,form').length, 0);
  assert.equal(exported.querySelectorAll('[onerror],[onclick],[onload]').length, 0);
  assert([...exported.querySelectorAll('a[href]')].every(a => /^(https?:\/\/|#)/.test(a.getAttribute('href'))));
  assert(exported.querySelector('meta[http-equiv="Content-Security-Policy"]').content.includes("default-src 'none'"));
  assert.equal(exported.querySelectorAll('article h1,article h2,article h3,article h4').length, 5);
  assert(exported.querySelector('.sources').textContent.includes('original evidence'));
  const table = await renderNativeReport('# 设备选型\n\n## 成本\n\n| 方案 | 一次投入 | 长期成本 | 依据 |\n| --- | --- | --- | --- |\n| 边缘 | 100 | 200 | [测量](https://example.org/alias) |', sources, '', '设备选型');
  const withTable = new DOMParser().parseFromString(standaloneNativeReport('设备选型', table.html, table.headings, sources, {language:'chinese'}), 'text/html');
  assert.match(withTable.querySelector('.native-table-hint').textContent, /横向滑动/);
  assert.equal(withTable.querySelector('.native-table-scroll').tabIndex, 0);
  assert.equal(withTable.querySelectorAll('thead th[scope="col"]').length, 4);
  assert.equal(withTable.querySelectorAll('h1').length, 1);
  assert.equal(withTable.querySelector('header h1').id, 'native-section-0');
  assert.equal(withTable.querySelector('header h1').textContent, '设备选型');
  assert.equal(withTable.querySelector('nav a[href="#native-section-0"]'), null);
  assert.equal(withTable.querySelector('nav a[href="#native-section-1"]').textContent, '一、成本');
  assert.equal(withTable.querySelector('.report-requirements,header .muted'), null);
  assert.equal(nativeReportFilename('# 设备:选型 / 验证建议', '详尽的完整问题', '完整的项目名', '2026-12-01T06:00:00Z', 'html'), '设备 选型 验证建议-2026-12-01.html');
  assert.equal(nativeReportFilename('', '长'.repeat(100), undefined, '2026-12-01', 'pdf'), '长'.repeat(32) + '-2026-12-01.pdf');
  const {diagramLayout, renderControlledDiagram, prepareControlledDiagrams} = load('lib/research/nativeDiagram.ts');
  const graph = {kind: 'flow', title: '根据资料整理', nodes: [{id: 'a', label: '<script>alert(1)</script>'}, {id: 'b', label: '结果'}], edges: [{from: 'a', to: 'b', label: '</svg><img src=x onerror=alert(1)>'}], source_urls: ['https://example.org/alias']};
  for (const kind of ['flow', 'mindmap', 'architecture']) {
    const graphHtml = renderControlledDiagram(JSON.stringify({...graph, kind}), sources);
    assert(graphHtml, kind + ' diagram was not rendered');
    const graphDoc = new dom.window.DOMParser().parseFromString(graphHtml, 'text/html');
    assert.equal(graphDoc.querySelectorAll('svg').length, 1);
    assert.equal(graphDoc.querySelectorAll('script,img,iframe,foreignObject,image,use,animate').length, 0);
    assert.equal(graphDoc.querySelectorAll('[onclick],[onerror],[onload]').length, 0);
    assert.equal(graphDoc.querySelectorAll('svg a,svg [href],svg [xlink\\:href]').length, 0);
    assert([...graphDoc.querySelectorAll('a[href]')].every(a => sourceLookup(sources)(a.getAttribute('href')) !== undefined));
  }
  for (const invalid of [{...graph, click: 'javascript:alert(1)'}, {...graph, source_urls: ['https://unknown.example/']}, {...graph, edges: [{from: 'a', to: 'missing'}]}, {...graph, nodes: [{id: 'a', label: 'one'}, {id: 'a', label: 'two'}]}, {...graph, nodes: [{id: 'a', label: 'one', href: 'https://evil.invalid'}]}]) {
    assert.equal(renderControlledDiagram(JSON.stringify(invalid), sources), null);
  }
  const diagramMarkdown = '```research-diagram\n' + JSON.stringify(graph) + '\n```';
  const ids = ['mapping', 'image', 'amcl', 'graph', 'continue', 'localize', 'other', 'result'];
  const edges = [['mapping','image'],['image','amcl'],['mapping','graph'],['graph','continue'],['graph','localize'],['other','result']];
  for (const cycle of [[], [['localize','mapping'],['amcl','amcl']]]) {
    const {width, height, positions, routes} = diagramLayout({...graph, nodes: ids.map(id => ({id, label: id})), edges: [...edges, ...cycle].map(([from, to]) => ({from, to}))});
    assert(width <= 620);
    assert.equal(routes.length, edges.length + cycle.length);
    if (!cycle.length) assert.deepEqual(['amcl', 'continue', 'localize'].map(node => positions.get(node).y), [324, 324, 324]);
    for (const route of routes) {
      assert(route.every(({x, y}) => x >= 0 && y >= 0 && x <= width && y <= height));
      for (let index = 1; index < route.length; index++) {
        const [{x: x1, y: y1}, {x: x2, y: y2}] = route.slice(index - 1, index + 1);
        for (const {x, y} of positions.values()) {
          assert(!(Math.max(x1,x2) > x-78 && Math.min(x1,x2) < x+78 && Math.max(y1,y2) > y-33 && Math.min(y1,y2) < y+33));
        }
      }
    }
  }
  assert.equal(prepareControlledDiagrams(diagramMarkdown, sources).figures.length, 1);
  const diagramReport = await renderNativeReport(diagramMarkdown, sources);
  const diagramDoc = new dom.window.DOMParser().parseFromString(diagramReport.html, 'text/html');
  assert.equal(diagramDoc.querySelectorAll('svg').length, 1);
  assert.equal(diagramDoc.querySelectorAll('script,img,foreignObject').length, 0);
  const manyDiagrams = Array(14).fill(diagramMarkdown).join('\n\n');
  for (const [type,count] of [['research_report',12],['detailed_report',14],['deep',14]]) {
    const rendered = await renderNativeReport(manyDiagrams, sources, '', '', type);
    assert.equal(new DOMParser().parseFromString(rendered.html, 'text/html').querySelectorAll('article svg, figure.native-diagram svg').length, count);
  }
  const {cachedNativeImages, embedCachedImages} = load('lib/research/nativeImages.ts');
  const taskId = 'a'.repeat(32), requestId = 'b'.repeat(32);
  const imageSource = {...sources[0], document_id: 'web:fixture', platform: 'web', content: 'Original read evidence'};
  const candidate = {asset_id: 'c'.repeat(64), document_id: 'web:fixture', source_url: imageSource.url, url: 'https://example.org/image.png', caption: 'source image', status: 'discovered', visual_analysis: false};
  const record = {image_request_id: requestId, task_id: taskId, asset_id: candidate.asset_id, status: 'cached', source_url: candidate.source_url, caption: 'source image', visual_analysis: false, content_path: '/api/native/images/' + requestId + '/content', candidate, sha256: 'd'.repeat(64), mime_type: 'image/png', width: 64, height: 64};
  const images = cachedNativeImages(taskId, [imageSource], {candidates: [candidate], requests: [record]});
  assert.equal(images.length, 1);
  assert.equal(images[0].localUrl, '/api/local/api/native/images/' + requestId + '/content');
  for (const change of [{status: 'running'}, {task_id: 'e'.repeat(32)}, {mime_type: 'image/svg+xml'}, {visual_analysis: true}, {width: 4000000}, {content_path: 'https://evil.invalid/image.png'}, {candidate: {...candidate, url: 'https://evil.invalid/other.png'}}, {source_url: 'https://unknown.example/'}]) {
    assert.equal(cachedNativeImages(taskId, [imageSource], {candidates: [candidate], requests: [{...record, ...change}]}).length, 0);
  }
  assert.equal(cachedNativeImages(taskId, [{...imageSource, content: ''}], {candidates: [candidate], requests: [record]}).length, 0);
  const previousFetch = global.fetch; let fetched = 0;
  global.fetch = async () => {fetched++; throw Error('unexpected network');};
  try {await assert.rejects(embedCachedImages([{...images[0], localUrl: 'https://evil.invalid/track'}])); assert.equal(fetched, 0);}
  finally {global.fetch = previousFetch;}
  console.log(JSON.stringify({scope: 'actual TS markdown/sanitizer/export in local JSDOM; not browser or PDF acceptance', passed: ['sanitized report and standalone export', 'real source aliases only, no forged citation attributes', 'hierarchical heading parents', 'escaped title, source metadata and content', 'controlled diagram types, escaped labels, strict schema and source-bound captions', 'only task/source-bound cached PNG paths display; export rejects remote fetch']}, null, 2));
  dom.window.close();
})().catch(error => {console.error(error); process.exitCode = 1; dom.window.close();});
