'use client';
import {ReactNode, useEffect, useId, useRef} from 'react';

export default function ResearchDialog({open, title, onClose, children}: {open: boolean; title: string; onClose: () => void; children: ReactNode}) {
  const dialog = useRef<HTMLDialogElement>(null), titleId = useId();
  const close = useRef(onClose); close.current = onClose;
  useEffect(() => {
    const element = dialog.current;
    if (!element) return;
    if (open && !element.open) element.showModal();
    if (!open && element.open) element.close();
  }, [open]);
  return <dialog ref={dialog} aria-labelledby={titleId} onCancel={event => {event.preventDefault(); close.current();}} onClose={() => close.current()} className="m-auto max-h-[86dvh] w-[650px] max-w-[calc(100vw-30px)] overflow-y-auto rounded border border-ink/20 bg-paper p-6 text-ink shadow-xl backdrop:bg-black/30 sm:p-8">
    <header className="mb-6 flex items-center justify-between gap-5"><h2 id={titleId} className="font-display text-2xl">{title}</h2><button type="button" aria-label={'关闭' + title} onClick={onClose} className="px-2 text-2xl leading-none">×</button></header>
    {children}
  </dialog>;
}
