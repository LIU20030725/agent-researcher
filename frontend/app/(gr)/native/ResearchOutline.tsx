import type {NativeOutlineItem} from '@/lib/research/nativeDraft';

export default function ResearchOutline({outline, tree, compact = false}: {outline: string[]; tree?: NativeOutlineItem[] | null; compact?: boolean}) {
  const items = tree?.length ? tree : outline.map(title => ({title, children: []}));
  function list(rows: NativeOutlineItem[], level: number) {
    return <ol className={'list-decimal pl-5 ' + (level ? 'mt-3 space-y-2 text-sm text-ink/70' : compact ? 'space-y-2 text-sm' : 'space-y-4')}>{rows.map((item, index) => <li key={index}><span className="whitespace-pre-wrap">{item.title}</span>{item.children?.length > 0 && level < 5 && list(item.children, level + 1)}</li>)}</ol>;
  }
  return items.length ? list(items, 0) : <p className="text-sm text-ink/60">等待在对话中整理提纲。</p>;
}
