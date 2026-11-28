import React, {useSyncExternalStore} from 'react';

let route = '/native/projects';
const listeners = new Set<() => void>();
export function currentRoute() {return route;}
export function setRoute(href: string) {
  const destination = new URL(href, 'https://research.invalid');
  if (destination.origin !== 'https://research.invalid' || !/^\/native(?:\/|$)/.test(destination.pathname)) throw new Error('不支持此项目地址。');
  window.agentResearcherHostApp?.setDraftState(null);
  route = destination.pathname + destination.search;
  for (const listener of listeners) listener();
}
function subscribe(listener: () => void) {listeners.add(listener); return () => {listeners.delete(listener);};}
export function useRoute() {return useSyncExternalStore(subscribe, currentRoute, currentRoute);}
export function usePathname() {return useRoute().split('?')[0];}
export function useSearchParams() {return new URLSearchParams(useRoute().split('?')[1] || '');}
export function useRouter() {return {push: setRoute, replace: setRoute, refresh: () => {for (const listener of listeners) listener();}};}
type LinkProps = React.AnchorHTMLAttributes<HTMLAnchorElement> & {href: string; prefetch?: boolean; replace?: boolean; scroll?: boolean};
export default function Link({href, onClick, prefetch: _prefetch, replace: _replace, scroll: _scroll, ...props}: LinkProps) {
  return <a {...props} href={href} onClick={event => {
    onClick?.(event);
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.altKey || event.shiftKey || props.target === '_blank') return;
    if (href.startsWith('/native')) {event.preventDefault(); setRoute(href);}
  }}/>;
}
