export const scopePeriods = ['不限', '近一年', '近三年', '近五年', '自定义'] as const;
export const scopeRegions = ['全球', '中国', '美国', '欧洲', '日本'] as const;
export function dateOnly(value: Date): string {
  return [value.getFullYear(), String(value.getMonth() + 1).padStart(2, '0'), String(value.getDate()).padStart(2, '0')].join('-');
}
export function relativeDates(years: number, today = new Date()): {date_from: string; date_to: string} {
  const year = today.getFullYear() - years, month = today.getMonth();
  const day = Math.min(today.getDate(), new Date(year, month + 1, 0).getDate());
  return {date_from: dateOnly(new Date(year, month, day)), date_to: dateOnly(today)};
}
export function periodLabel(from: string | null, to: string | null, today = new Date()): string {
  if (!from && !to) return '不限';
  for (const [years, label] of [[1, '近一年'], [3, '近三年'], [5, '近五年']] as const) {
    const range = relativeDates(years, today);
    if (from === range.date_from && to === range.date_to) return label;
  }
  return '自定义';
}
export function selectedRegions(value: string): string[] {
  const values = value.split(/[、,，]/).map(item => item.trim()).filter(Boolean);
  return values.length ? values : ['全球'];
}
