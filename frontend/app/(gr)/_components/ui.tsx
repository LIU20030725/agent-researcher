'use client';
import {uiLabel,uiDate} from '@/lib/research/labels';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';
import { useBackend } from './backend';
import { useLinks } from './mode';
import { SettingsButton } from './Settings';
import {ResearchRelayBadge} from './ResearchRelay';
import { openSettings } from './preferences';
import {warmDouyinBrowser} from './DouyinBrowserConnection';

export const clock = (seconds: number) => {
  const s = Math.max(0, Math.floor(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}`;
};

export const Eye = ({ children, className = '' }: { children: React.ReactNode; className?: string }) => (
  <p className={`gr-eye ${className}`}>{children}</p>
);

export const Arrow = ({ className = '' }: { className?: string }) => (
  <svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" strokeWidth="1.5" aria-hidden="true" className={className}>
    <path d="M2.5 8h11M9.5 4l4 4-4 4" />
  </svg>
);

const bare = (url: string) => url.replace(/^https?:\/\//, '');

/** Which Python backend this browser talks to; the address is changed in Settings. */
export function Connection() {
  const backend = useBackend();
  const label = uiLabel(backend.status);
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      aria-label={`后端：${label}`}
      onClick={() => openSettings('backend')}
      className={`inline-flex h-8 items-center gap-2.5 font-code text-[11px] tracking-[0.06em] transition-colors ${
        backend.status === 'offline' ? 'text-rubric' : 'text-ink-3 hover:text-ink'
      }`}
    >
      <i
        className={`h-2 w-2 ${backend.status === 'online' ? 'bg-ink' : backend.status === 'offline' ? 'bg-rubric' : 'animate-[gr-blink_1s_steps(2,jump-none)_infinite] bg-ink-3'}`}
        aria-hidden="true"
      />
      <span>后端</span>
      <span className="underline decoration-rule underline-offset-4">{label}</span>
    </button>
  );
}

export function TopBar() {
  const current = usePathname();
  const links = useLinks();
  const native = current.startsWith('/native') || current === '/';
  useEffect(() => {if (native) void warmDouyinBrowser();}, [native]);
  const [entry,setEntry]=useState<'codex'|'api'>('codex');
  useEffect(()=>{const sync=()=>{try{setEntry(localStorage.getItem('native-entry-provider')==='api'?'api':'codex');}catch{}};sync();window.addEventListener('native-entry-change',sync);return()=>window.removeEventListener('native-entry-change',sync)},[]);
  function chooseEntry(value:'codex'|'api'){const event=new CustomEvent('native-entry-select',{detail:value,cancelable:true});if(!window.dispatchEvent(event))return;setEntry(value);try{localStorage.setItem('native-entry-provider',value);}catch{}window.dispatchEvent(new Event('native-entry-change'));}
  const home = native ? '/native/projects?new=1' : links.home;
  const navItems = [
    { href: '/native/projects', label: "项目库", short: "项目库" },
    { href: home, label: "新建研究", short: "新建" },
    ...(!native ? [{ href: links.archive, label: "归档", short: "归档" }] : []),
    ...(!native ? [{ href: 'https://docs.gptr.dev', label: "文档", short: "文档" }] : []),
  ];
  if(native)return <header className="sticky top-0 z-40 flex min-h-16 flex-wrap items-center gap-x-5 gap-y-2 border-b border-rule-soft bg-paper/95 px-4 py-3 backdrop-blur sm:px-7"><Link href="/native/projects" className="inline-flex items-center gap-2 whitespace-nowrap text-[15px] font-semibold gr-brand"><span className="gr-brand-icon" aria-hidden="true"/>Agent Researcher</Link><nav className="ml-auto flex gap-5 text-xs text-ink/65" aria-label="主导航"><Link href="/native/projects">项目库</Link><Link href="/native/projects?new=1" onClick={event=>{if(current==='/native/projects'){event.preventDefault();window.dispatchEvent(new Event('native-create-research'));}}}>新建研究</Link></nav><select aria-label="使用入口" className="border border-ink/20 bg-transparent px-2 py-1 text-[11px]" value={entry} onChange={event=>chooseEntry(event.target.value as 'codex'|'api')}><option value="codex">Codex 端</option><option value="api">独立网页 / API</option></select>{entry==='codex'&&<ResearchRelayBadge/>}<SettingsButton/></header>;
  return (
    <header className="sticky top-0 z-40 grid min-h-16 grid-cols-[1fr_auto] items-center border-b border-rule-soft bg-paper/90 px-5 backdrop-blur md:grid-cols-[1fr_auto_1fr] md:px-8">
      <Link href={native ? '/native/projects' : home} className="inline-flex items-center gap-2.5 whitespace-nowrap text-[16px] font-semibold tracking-[-0.015em] gr-brand">
        <span className="gr-brand-icon" aria-hidden="true" />
        Agent Researcher
      </Link>
      <nav className="hidden gap-8 text-[14px] font-medium text-ink-2 md:flex" aria-label="主导航">
        {navItems.map((item) => (
          <Link
            key={item.href}
            href={item.href}
            aria-current={current === item.href ? 'page' : undefined}
            className="transition-colors hover:text-ink aria-[current=page]:text-ink aria-[current=page]:underline aria-[current=page]:decoration-rubric aria-[current=page]:underline-offset-[22px]"
          >
            {item.label}
          </Link>
        ))}
      </nav>
      <div className="flex items-center gap-3 justify-self-end">
        <nav className="flex gap-5 text-[14px] font-medium text-ink-2 md:hidden" aria-label="主导航">
          {navItems.slice(0, 2).map((item) => (
            <Link
              key={item.href}
              href={item.href}
              aria-current={current === item.href ? 'page' : undefined}
              className="aria-[current=page]:text-ink aria-[current=page]:underline aria-[current=page]:decoration-rubric aria-[current=page]:underline-offset-[6px]"
            >
              {item.short}
            </Link>
          ))}
        </nav>
        <div className="flex items-center gap-1">
          <SettingsButton />
        </div>
      </div>
      {native && <label className="col-span-2 mb-2 flex justify-end md:col-span-3"><span className="sr-only">使用入口</span><select aria-label="使用入口" className="border border-ink/20 bg-transparent px-2 py-1 text-[11px]" value={entry} onChange={event=>chooseEntry(event.target.value as 'codex'|'api')}><option value="codex">Codex 端</option><option value="api">独立网页 / API</option></select></label>}
    </header>
  );
}
