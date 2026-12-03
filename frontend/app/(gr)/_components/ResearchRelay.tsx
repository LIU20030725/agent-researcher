'use client';
import {researchHostApp} from '@/lib/research/hostApp';
import {useResearchHostApp} from '@/lib/research/useResearchHostApp';
import {useEffect, useSyncExternalStore} from 'react';
import {initializeRelay, refreshRelay, relayServerSnapshot, relaySnapshot, subscribeRelay} from '@/lib/research/relay';

export function useResearchRelay() {return useSyncExternalStore(subscribeRelay, relaySnapshot, relayServerSnapshot);}

export function ResearchRelayBadge() {
  const relay = useResearchRelay();
  const host = useResearchHostApp();
  if (researchHostApp()) return <span className="text-[10px] text-ink/50">{host.connected ? '会话已连接' : '连接中…'}</span>;
  return <span title={relay.notice || (relay.phase === 'connected' ? '此标签页已连接打开它的 Codex 会话' : '从 Codex 的连接卡打开主页以连接当前会话')} className="text-[10px] text-ink/50">{relay.phase === 'connected' ? '会话已连接' : relay.phase === 'pairing' ? '连接中…' : '会话未连接'}</span>;
}

export default function ResearchRelay() {
  useEffect(() => {
    if (researchHostApp()) return;
    void initializeRelay();
    const timer = setInterval(() => {void refreshRelay();}, 3000);
    return () => clearInterval(timer);
  }, []);
  return null;
}
