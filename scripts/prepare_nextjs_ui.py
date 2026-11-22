"""Prepare the pinned Next UI copy only. Does not run npm or start a service.
Run from any directory with Python 3.12+. Then, separately within the approved
preparation operation: npm install --prefix frontend --registry
https://registry.npmjs.org --ignore-scripts --no-audit --no-fund
"""
from pathlib import Path
import json
import shutil
import subprocess

PIN = 'ddd4db36208d9c8e49f3b2436efda97baecb5433'
ROOT = Path(__file__).resolve().parents[1]
UPSTREAM = ROOT / 'upstream'
SOURCE = UPSTREAM / 'frontend/nextjs'
DEST = ROOT / 'frontend'

def git(*args):
    return subprocess.check_output(['git', '-C', str(UPSTREAM), *args], text=True, encoding='utf-8').strip()

def main():
    if DEST.exists() or DEST.is_symlink():
        raise SystemExit('Refusing existing frontend; nothing overwritten.')
    if Path(git('rev-parse', '--show-toplevel')).resolve() != UPSTREAM.resolve():
        raise SystemExit('Upstream must be its own Git checkout.')
    if git('rev-parse', 'HEAD') != PIN or git('status', '--porcelain', '--untracked-files=no'):
        raise SystemExit('Pinned upstream must be at the expected commit and tracked-clean.')
    directories = ['lib', 'helpers', 'public', 'app/(gr)']
    files = ['tailwind.config.ts', 'postcss.config.mjs', 'tsconfig.json']
    for name in directories + files:
        path = SOURCE / name
        if not path.exists() or not path.resolve().is_relative_to(UPSTREAM.resolve()):
            raise SystemExit('Missing or redirected source: ' + name)
        if path.is_dir():
            for child in path.rglob('*'):
                if child.is_symlink() or (hasattr(child, 'is_junction') and child.is_junction()):
                    raise SystemExit('Refusing redirected copy input: ' + str(child))
    DEST.mkdir(exist_ok=False)
    # A failed preparation is retained for inspection, never recursively removed.
    for name in ['lib', 'helpers', 'public']:
        shutil.copytree(SOURCE / name, DEST / name)
    (DEST / 'app').mkdir()
    shutil.copytree(SOURCE / 'app/(gr)', DEST / 'app/(gr)')
    for name in files:
        shutil.copyfile(SOURCE / name, DEST / name)
    def write(name, value):
        path = DEST / name
        if not path.resolve().is_relative_to(DEST.resolve()):
            raise RuntimeError('Destination outside frontend')
        path.write_text(value, encoding='utf-8')
    write('app/layout.tsx', 'import "./globals.css";\nexport default function RootLayout({children}:{children:React.ReactNode}) {return <html lang="en"><body>{children}</body></html>}\n')
    write('app/globals.css', '@tailwind base;\n@tailwind components;\n@tailwind utilities;\nbody{margin:0;background:#EEE7D8;}\n.gr-local-fonts{--font-display:"Gelasio";--font-body:"Instrument Sans Variable";--font-code:"JetBrains Mono Variable";}\n')
    package = {
        'name':'codex-research-next-local', 'version':'0.1.0', 'private':True,
        'scripts':{'dev':'next dev -H 127.0.0.1 -p 3100','build':'next build','start':'next start -H 127.0.0.1 -p 3100','typecheck':'tsc --noEmit'},
        'dependencies':{'next':'14.2.35','react':'18.3.1','react-dom':'18.3.1','remark':'15.0.1','remark-html':'16.0.1','remark-gfm':'4.0.1','isomorphic-dompurify':'2.22.0','uuid':'11.1.0','@fontsource/gelasio':'5.2.5','@fontsource-variable/instrument-sans':'5.2.8','@fontsource-variable/jetbrains-mono':'5.2.8'},
        'devDependencies':{'typescript':'5.8.3','@types/node':'22.15.30','@types/react':'18.3.23','@types/react-dom':'18.3.7','@types/uuid':'10.0.0','tailwindcss':'3.4.17','postcss':'8.5.6','autoprefixer':'10.4.21'}
    }
    write('package.json', json.dumps(package, indent=2)+'\n')
    write('next.config.mjs', '''export default { poweredByHeader:false, experimental:{cpus:2}, async headers(){return [{source:"/:path*",headers:[{key:"Content-Security-Policy",value:"connect-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'self'"}]}]}};
''')
    layout = (DEST / 'app/(gr)/layout.tsx').read_text(encoding='utf-8')
    start = layout.index('const display =')
    end = layout.index('export const metadata')
    layout = layout[:start] + layout[end:]
    layout = layout.replace("import { Gelasio, Instrument_Sans, JetBrains_Mono } from 'next/font/google';", "import '@fontsource/gelasio/400.css';\nimport '@fontsource/gelasio/500.css';\nimport '@fontsource/gelasio/600.css';\nimport '@fontsource-variable/instrument-sans';\nimport '@fontsource-variable/jetbrains-mono';")
    layout = layout.replace('${display.variable} ${body.variable} ${code.variable}', 'gr-local-fonts')
    write('app/(gr)/layout.tsx', layout)
    write('PREPARATION.json', json.dumps({'upstream_commit':PIN,'source':'upstream/frontend/nextjs','copied_directories':directories,'copied_configs':files,'status':'source preparation only; API adaptation and external-request removal pending; not runnable product acceptance','changes':['minimal root layout without analytics','same font families via local npm fonts','exact dependency requests pending registry verification and package-lock','same-origin content policy; no service startup'],'license':'Original upstream declarations retained where copied; project license not inferred.'},indent=2)+'\n')
    if git('status', '--porcelain', '--untracked-files=no'):
        raise RuntimeError('Upstream changed concurrently; stop and inspect.')
    print('Prepared source copy at ' + str(DEST) + '; npm was not executed.')

if __name__ == '__main__':
    main()
