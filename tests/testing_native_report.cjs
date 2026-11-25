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
  const {renderNativeReport, standaloneNativeReport, sourceLookup, publicSourceUrl} = load('lib/research/nativeReport.ts');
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
  const output = standaloneNativeReport('</title><script>evil</script>', rendered.html, rendered.headings, sources, {model: '<img src=x>', status: '<iframe>'});
  const exported = new dom.window.DOMParser().parseFromString(output, 'text/html');
  assert.equal(exported.querySelectorAll('script,img,iframe,object,embed,base,form').length, 0);
  assert.equal(exported.querySelectorAll('[onerror],[onclick],[onload]').length, 0);
  assert([...exported.querySelectorAll('a[href]')].every(a => /^(https?:\/\/|#)/.test(a.getAttribute('href'))));
  assert(exported.querySelector('meta[http-equiv="Content-Security-Policy"]').content.includes("default-src 'none'"));
  assert.equal(exported.querySelectorAll('article h1,article h2,article h3,article h4').length, 5);
  assert(exported.querySelector('.sources').textContent.includes('original evidence'));
  console.log(JSON.stringify({scope: 'actual TS markdown/sanitizer/export in local JSDOM; not browser or PDF acceptance', passed: ['sanitized report and standalone export', 'real source aliases only, no forged citation attributes', 'hierarchical heading parents', 'escaped title, source metadata and content']}, null, 2));
  dom.window.close();
})().catch(error => {console.error(error); process.exitCode = 1; dom.window.close();});
