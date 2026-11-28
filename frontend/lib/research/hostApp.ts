import {useSyncExternalStore} from 'react';

export type SavedDraftReference = {draft_id: string; version: number; expected_hash: string};
export type HostAppState = {connected: boolean; notice: string};
export type HostDraftState = SavedDraftReference & {available: boolean};
export interface ResearchHostApp {
  request(path: string, init?: RequestInit): Promise<Response>;
  navigate(href: string): void;
  snapshot(): HostAppState;
  subscribe(listener: () => void): () => void;
  setDraftState(state: HostDraftState | null): void;
  sendDraft(reference: SavedDraftReference): Promise<void>;
}
declare global {interface Window {agentResearcherHostApp?: ResearchHostApp}}

export function researchHostApp() {
  return typeof window === 'undefined' ? undefined : window.agentResearcherHostApp;
}
const emptyState: HostAppState = {connected: false, notice: ''};
const subscribe = (listener: () => void) => researchHostApp()?.subscribe(listener) || (() => {});
const snapshot = () => researchHostApp()?.snapshot() || emptyState;
export function useResearchHostApp() {
  return useSyncExternalStore(subscribe, snapshot, () => emptyState);
}
export function researchFetch(input: string, init?: RequestInit): Promise<Response> {
  const host = researchHostApp();
  return host ? host.request(input, init) : fetch(input, init);
}
export function navigateResearch(href: string) {
  const host = researchHostApp();
  if (host) host.navigate(href);
  else window.location.assign(href);
}
export function replaceResearch(href: string) {
  const host = researchHostApp();
  if (host) host.navigate(href);
  else window.history.replaceState(null, '', href);
}
