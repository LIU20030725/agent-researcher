'use client';
import {ReactNode, useEffect, useId, useRef} from 'react';

export default function ResearchDialog({open, title, onClose, children, footer}: {open: boolean; title: string; onClose: () => void; children: ReactNode; footer?: ReactNode}) {
  const dialog = useRef<HTMLDialogElement>(null), titleId = useId();
  const body = useRef<HTMLDivElement>(null), scrollTop = useRef(0);
  const close = useRef(onClose); close.current = onClose;
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) {
      element.showModal();
      if (body.current) body.current.scrollTop = scrollTop.current;
    }
    if (!open && element.open) {
      scrollTop.current = body.current?.scrollTop ?? 0;
      element.close();
    }
  }, [open]);
  const header = <header className={'flex items-center justify-between gap-5 ' + (footer ? 'shrink-0 border-b border-ink/15 px-5 py-3 sm:px-8' : 'mb-6')}><h2 id={titleId} className="font-display text-2xl">{title}</h2><button type="button" aria-label={'关闭' + title} onClick={onClose} className="min-h-11 min-w-11 px-2 text-2xl leading-none">×</button></header>;
  return <dialog ref={dialog} aria-labelledby={titleId} onCancel={event => {event.preventDefault(); close.current();}} onClose={() => close.current()} className={'m-auto max-h-[86dvh] w-[650px] max-w-[calc(100vw-30px)] rounded border border-ink/20 bg-paper text-ink shadow-xl backdrop:bg-black/30 ' + (footer ? 'overflow-hidden p-0' : 'overflow-y-auto p-6 sm:p-8')}>
    {footer ? <div className="flex max-h-[calc(86dvh-2px)] min-h-0 flex-col">
      {header}
      <div ref={body} className="min-h-0 overflow-y-auto overscroll-contain px-5 py-4 sm:px-8">{children}</div>
      <footer className="flex shrink-0 items-center justify-end gap-3 border-t border-ink/15 px-5 py-3 sm:px-8">{footer}</footer>
    </div> : <>{header}{children}</>}
  </dialog>;
}
