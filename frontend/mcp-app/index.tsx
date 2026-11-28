import React, {useEffect, useState} from 'react';
import {createRoot} from 'react-dom/client';
import ProjectLibrary from '../app/(gr)/native/ProjectLibrary';
import ProjectScreen from '../app/(gr)/native/ProjectScreen';
import DraftScreen from '../app/(gr)/native/DraftScreen';
import DraftLibrary from '../app/(gr)/native/DraftLibrary';
import NativeScreen from '../app/(gr)/native/NativeScreen';
import {TopBar} from '../app/(gr)/_components/ui';
import {SettingsDialog} from '../app/(gr)/_components/Settings';
import {ResearchAppBridge} from './bridge';
import {useRoute} from './router';
import {useResearchHostApp} from '../lib/research/hostApp';

const host = new ResearchAppBridge();
window.agentResearcherHostApp = host;

function Screen() {
  const route = useRoute();
  const url = new URL(route, 'https://research.invalid');
  const draft = url.pathname.match(/^\/native\/drafts\/([a-f0-9]{32})$/);
  const project = url.pathname.match(/^\/native\/projects\/([a-f0-9]{32})$/);
  const plan = url.pathname.match(/^\/native\/plans\/([a-f0-9]{32})$/);
  if (draft) return <DraftScreen key={draft[1]} draftId={draft[1]}/>;
  if (project) return <ProjectScreen key={project[1]} rootId={project[1]} initialNodeId={url.searchParams.get('node_id') || undefined}/>;
  if (plan) return <NativeScreen key={plan[1]} planId={plan[1]}/>;
  if (url.pathname === '/native/projects') return <ProjectLibrary key={url.searchParams.get('new') || 'library'} initialCreating={url.searchParams.get('new') === '1'}/>;
  if (url.pathname === '/native') {
    if (url.searchParams.has('task_id') || url.searchParams.has('plan_id')) return <NativeScreen key={route} taskId={url.searchParams.get('task_id') || undefined} planId={url.searchParams.get('plan_id') || undefined} rootId={url.searchParams.get('root_id') || undefined} nodeId={url.searchParams.get('node_id') || undefined}/>;
    if (url.searchParams.has('draft_id')) return <DraftScreen key={route} draftId={url.searchParams.get('draft_id')!}/>;
    return <DraftLibrary/>;
  }
  return <main className="mx-auto max-w-3xl p-8"><p role="alert">此研究页面不存在。</p><button className="gr-btn mt-5" onClick={() => host.navigate('/native/projects')}>返回项目库</button></main>;
}
function App() {
  const connection = useResearchHostApp();
  const [error, setError] = useState('');
  useEffect(() => {
    const external = (event: MouseEvent) => {
      if (event.defaultPrevented || event.button !== 0) return;
      const anchor = (event.target as Element | null)?.closest<HTMLAnchorElement>('a[href]');
      if (!anchor || anchor.download || !/^https?:\/\//.test(anchor.getAttribute('href') || '')) return;
      event.preventDefault();
      host.openExternal(anchor.href).catch(issue => setError(issue instanceof Error ? issue.message : '未能打开来源链接。'));
    };
    document.addEventListener('click', external);
    return () => document.removeEventListener('click', external);
  }, []);
  return <div className="gr gr-local-fonts min-h-screen w-full bg-paper font-body text-ink"><div className="gr-grain" aria-hidden="true"/>{connection.connected?<><TopBar/>{error&&<p role="alert" className="px-7 py-3 text-sm text-rubric">{error}</p>}<Screen/><SettingsDialog/></>:<main className="mx-auto max-w-3xl p-8"><p role="status">{connection.notice}</p></main>}</div>;
}
createRoot(document.getElementById('root')!).render(<App/>);
void host.connect();
