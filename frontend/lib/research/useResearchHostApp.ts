'use client';

import {useSyncExternalStore} from 'react';
import {researchHostApp, type HostAppState} from './hostApp';

const emptyState: HostAppState = {connected: false, notice: ''};
const subscribe = (listener: () => void) => researchHostApp()?.subscribe(listener) || (() => {});
const snapshot = () => researchHostApp()?.snapshot() || emptyState;
export function useResearchHostApp() {
  return useSyncExternalStore(subscribe, snapshot, () => emptyState);
}
