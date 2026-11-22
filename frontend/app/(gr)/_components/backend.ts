'use client';

import { useEffect, useSyncExternalStore } from 'react';
const getHost=()=>'';

export type BackendStatus = 'checking' | 'online' | 'offline';

interface BackendState {
  host: string;
  status: BackendStatus;
  documents: string[];
}

const initial: BackendState = { host: '', status: 'checking', documents: [] };
let state = initial;
let started = false;
const listeners = new Set<() => void>();

const set = (patch: Partial<BackendState>) => {
  state = { ...state, ...patch };
  listeners.forEach((l) => l());
};

async function check(host = state.host) {
  set({ host, status: 'checking' });
  try {
    // A backend busy with a run can stall its event loop for seconds; that is not offline.
    const res = await fetch('/api/local/health', { signal: AbortSignal.timeout(10_000) });
    if (!res.ok) throw new Error(String(res.status));
    const data: unknown = await res.json();
    const files = (data as { files?: unknown }).files;
    set({ status: 'online', documents: Array.isArray(files) ? files.filter((f): f is string => typeof f === 'string') : [] });
  } catch {
    set({ status: 'offline', documents: [] });
  }
}

/** Saves the address the same way the current app reads it, so both UIs follow it. */
function setHost(_url:string) {void check('');}
async function upload(_file:File):Promise<void>{throw new Error('Uploads are not enabled. Select explicit authorized local paths in Research settings.');}
async function remove(_name:string):Promise<void>{throw new Error('Local file deletion is not supported.');}

const subscribe = (listener: () => void) => {
  listeners.add(listener);
  return () => listeners.delete(listener);
};

/** Whether the Python backend answers, shared by every component on the page. */
export function useBackend() {
  const snapshot = useSyncExternalStore(subscribe, () => state, () => initial);

  useEffect(() => {
    if (started) return;
    started = true;
    if (new URLSearchParams(window.location.search).get('backend') === 'offline') {
      set({ host: getHost(), status: 'offline' });
      return;
    }
    void check(getHost());
  }, []);

  return { ...snapshot, check: () => check(), setHost, upload, remove };
}
