import type { SpendData, SpendRow } from './types';
export type Grouping = 'model' | 'role' | 'owner_label';
interface SpendGroup extends Pick<SpendRow, 'in' | 'cached' | 'out' | 'usage_incomplete'> {
  label: string;
  sessions: number;
}
export function percent(part: number | null, total: number | null) {
  return part === null || total === null ? null : total > 0 ? Math.min(100, Math.max(0, (part / total) * 100)) : 0;
}
export function add(a: number | null, b: number | null) {
  return a === null && b === null ? null : (a ?? 0) + (b ?? 0);
}
export function volume(tokens: Pick<SpendRow, 'in' | 'cached' | 'out'>) {
  return add(tokens.in, tokens.out);
}
export function groupSpend(rows: SpendRow[], by: Grouping): SpendGroup[] {
  const groups = new Map<string, SpendGroup>();
  for (const row of rows) {
    const label = by === 'model' ? `${row.harness} / ${row.model}` : row[by] || 'unknown';
    const group = groups.get(label) ?? {
      label,
      sessions: 0,
      in: null,
      cached: null,
      out: null,
      usage_incomplete: false,
    };
    group.sessions += row.sessions;
    group.usage_incomplete =
      group.usage_incomplete === true ||
      row.usage_incomplete === true ||
      row.in === null ||
      row.out === null ||
      row.cached === null
        ? true
        : group.usage_incomplete == null || row.usage_incomplete == null
          ? null
          : false;
    for (const field of ['in', 'cached', 'out'] as const) group[field] = add(group[field], row[field]);
    groups.set(label, group);
  }
  return [...groups.values()].sort((a, b) => (volume(b) ?? -1) - (volume(a) ?? -1) || a.label.localeCompare(b.label));
}
export function calendarDays(now: number, days: number) {
  const date = new Date(now * 1000);
  return Array.from({ length: days }, (_, i) => {
    const day = new Date(date.getFullYear(), date.getMonth(), date.getDate() - days + i + 1);
    return `${day.getFullYear()}-${String(day.getMonth() + 1).padStart(2, '0')}-${String(day.getDate()).padStart(2, '0')}`;
  });
}

// Category identity, never volume rank, chooses a neutral categorical colour.
export function categoryColor(label: string) {
  let hash = 0;
  for (const char of label) hash = (Math.imul(hash, 31) + char.charCodeAt(0)) | 0;
  return `var(--category-${(hash >>> 0) % 6})`;
}
export function concentration(data: SpendData) {
  const total = volume(data.totals);
  return percent(
    data.totals.top_session_tokens.reduce((sum, value) => sum + value, 0),
    total,
  );
}
export function lowerBound(tokens: Pick<SpendRow, 'in' | 'cached' | 'out' | 'usage_incomplete'>) {
  return tokens.usage_incomplete === true || tokens.in === null || tokens.out === null || tokens.cached === null;
}
export function aggregateVolume(entries: Pick<SpendRow, 'in' | 'cached' | 'out'>[]) {
  return entries.length ? entries.reduce<number | null>((sum, entry) => add(sum, volume(entry)), null) : 0;
}
