import type { SpendRow } from './types';
export type Grouping = 'model' | 'role' | 'owner_label';
interface SpendGroup extends Pick<SpendRow, 'in' | 'cached' | 'out'> { label: string; sessions: number }
export function percent(part: number, total: number) {
  return total > 0 ? Math.min(100, Math.max(0, part / total * 100)) : 0;
}
export function volume(tokens: Pick<SpendRow, 'in' | 'cached' | 'out'>) { return tokens.in + tokens.out; }
export function groupSpend(rows: SpendRow[], by: Grouping): SpendGroup[] {
  const groups = new Map<string, SpendGroup>();
  for (const row of rows) {
    const label = by === 'model' ? `${row.harness} / ${row.model}` : row[by] || 'unknown';
    const group = groups.get(label) ?? { label, sessions: 0, in: 0, cached: 0, out: 0 };
    for (const field of ['sessions', 'in', 'cached', 'out'] as const) group[field] += row[field];
    groups.set(label, group);
  }
  return [...groups.values()].sort((a, b) => volume(b) - volume(a) || a.label.localeCompare(b.label));
}
export function calendarDays(now: number, days: number) {
  const date = new Date(now * 1000);
  return Array.from({ length: days }, (_, i) => {
    const day = new Date(date.getFullYear(), date.getMonth(), date.getDate() - days + i + 1);
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
  });
}
