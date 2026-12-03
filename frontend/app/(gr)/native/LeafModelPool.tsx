'use client';

export default function LeafModelPool({models, value, disabled, onChange}: {
  models: {id: string; display_name: string}[];
  value: string[];
  disabled: boolean;
  onChange: (value: string[]) => void;
}) {
  return <fieldset disabled={disabled} className="mt-4 border-t border-ink/15 pt-3 text-xs">
    <legend className="pr-2">子题取证模型</legend>
    <p className="mb-2 text-ink/60">{value.length ? '主模型按子题分配已勾选模型，报告由主模型撰写。' : '未勾选时，所有子题与报告使用同一个模型。'}</p>
    <div className="flex flex-wrap gap-x-4 gap-y-2">
      {models.map(model => <label key={model.id} className="flex items-center gap-1.5">
        <input type="checkbox" checked={value.includes(model.id)}
          disabled={value.length >= 12 && !value.includes(model.id)}
          onChange={event => onChange(event.target.checked ? [...value, model.id] : value.filter(id => id !== model.id))}/>
        {model.display_name}
      </label>)}
    </div>
  </fieldset>;
}
