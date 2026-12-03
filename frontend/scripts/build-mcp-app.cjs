const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');
const ts = require('typescript');
const nextWebpack = require('next/dist/compiled/webpack/webpack');
nextWebpack.init();
const webpack = nextWebpack.webpack;
const frontend = path.resolve(__dirname, '..');
const output = path.join(frontend, 'mcp-app', 'dist');
fs.mkdirSync(output, {recursive: true});

function read(relative) {return fs.readFileSync(path.join(frontend, relative), 'utf8');}
function inlineCss(css, directory) {
  return css.replace(/url\((['"]?)([^)'"\s]+)\1\)/g, (match, quote, name) => {
    if (/^(data:|https?:|#)/.test(name)) return match;
    const filename = name.startsWith('/') ? path.join(frontend, 'public', name) : path.resolve(directory, name);
    const mime = filename.endsWith('.woff2') ? 'font/woff2' : filename.endsWith('.woff') ? 'font/woff' : 'image/png';
    return 'url("data:' + mime + ';base64,' + fs.readFileSync(filename).toString('base64') + '")';
  });
}
async function build() {
  const result = await new Promise((resolve, reject) => webpack({
    mode: 'production', target: ['web', 'es2020'], context: frontend,
    entry: './mcp-app/index.tsx', output: {path: output, filename: 'app.js'},
    devtool: false, performance: {hints: false}, optimization: {minimize: false},
    resolve: {extensions: ['.tsx', '.ts', '.js', '.jsx'], alias: {
      '@': frontend,
      'next/link$': path.join(frontend, 'mcp-app/router.tsx'),
      'next/navigation$': path.join(frontend, 'mcp-app/router.tsx'),
      'isomorphic-dompurify$': require.resolve('dompurify'),
    }},
    module: {rules: [{test: /\.[jt]sx?$/, exclude: /node_modules/, use: path.join(__dirname, 'mcp-ts-loader.cjs')}]},
    plugins: [new webpack.DefinePlugin({'process.env.NODE_ENV': JSON.stringify('production')})],
  }, (error, stats) => {
    if (error) return reject(error);
    if (stats.hasErrors()) return reject(new Error(stats.toString({all: false, errors: true})));
    resolve(stats.toJson({all: false, modules: true}));
  }));
  const configSource = ts.transpileModule(read('tailwind.config.ts'), {compilerOptions: {module: ts.ModuleKind.CommonJS}}).outputText;
  const moduleConfig = {exports: {}};
  new Function('module', 'exports', configSource)(moduleConfig, moduleConfig.exports);
  const config = moduleConfig.exports.default;
  config.content = [path.join(frontend, 'app/**/*.{ts,tsx}'), path.join(frontend, 'mcp-app/**/*.{ts,tsx}')];
  const postcss = require('postcss');
  const tailwind = require('tailwindcss');
  const baseCss = await postcss([tailwind(config)]).process(read('app/globals.css'), {from: undefined});
  const fonts = ['@fontsource/gelasio/400.css', '@fontsource/gelasio/500.css', '@fontsource/gelasio/600.css', '@fontsource-variable/instrument-sans/index.css', '@fontsource-variable/jetbrains-mono/index.css'];
  const fontCss = fonts.map(name => {const filename = require.resolve(name); return inlineCss(fs.readFileSync(filename, 'utf8'), path.dirname(filename));}).join('\n');
  const appCss = read('app/(gr)/gr.css').replace(/url\(['"]?\/(img\/gptr-mark\.png|agent-researcher\.png)['"]?\)/g, (_, asset) => {
    const data = fs.readFileSync(path.join(frontend, 'public', asset)).toString('base64');
    return `url("data:image/png;base64,${data}")`;
  });
  const css = baseCss.css + '\n' + fontCss + '\n' + appCss;
  const script = fs.readFileSync(path.join(output, 'app.js'), 'utf8').replace(/<\/script/gi, '<\\/script');
  const html = ('<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Agent Researcher</title><style>' + css.replace(/<\/style/gi, '<\\/style') + '</style></head><body><div id="root"></div><script>' + script + '</script></body></html>')
    .replace(/\r\n/g, '\n');
  fs.writeFileSync(path.join(output, 'index.html'), html);
  fs.writeFileSync(path.join(output, 'build.json'), JSON.stringify({ui_revision: 6, sha256: crypto.createHash('sha256').update(html).digest('hex'), bytes: Buffer.byteLength(html), modules: result.modules.map(module => module.name).filter(Boolean)}, null, 2));
  console.log('MCP App built: ' + path.relative(frontend, path.join(output, 'index.html')) + ' (' + Buffer.byteLength(html) + ' bytes)');
}
build().catch(error => {console.error(error.stack || error.message); process.exitCode = 1;});
