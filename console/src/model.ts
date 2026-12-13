import type { Activity, Session, SessionRow } from './types';
export const live = (row: SessionRow) => row.state === 'running' || row.state === 'launching';
export const troubled = (row: SessionRow) => !!row.problems.length || ['failed', 'interrupted', 'unknown'].includes(row.state);
export const start = (row: SessionRow) => row.started_at ?? row.created_at;
export const end = (row: SessionRow, now: number) => row.ended_at ?? (live(row) ? now : row.last_activity_at ?? start(row));
export const benign = (item: Activity) => ['no_match', 'differs', 'false'].includes(item.reason ?? '');
export const failed = (item: Activity) => item.s !== 'running' && !benign(item) && item.reason != null && item.reason !== 'ok';
export const activityKey = (item: Activity) => item.id ? `${item.k}:${item.id}` : `${item.k}:${item.n}`;
// Lines are append-only; a command's completion line updates its original card.
export function steps(items: Activity[]): Activity[] {
  const result = new Map<string, Activity>();
  for (const item of items) {
    const key = activityKey(item), previous = result.get(key);
    result.set(key, { ...previous, ...item, n: previous?.n ?? item.n });
  }
  return [...result.values()];
}
export function appendSession(previous: Session | undefined, incoming: Session): Session {
  const lines = new Map((previous?.activity ?? []).map(item => [item.n, item]));
  for (const item of incoming.activity) lines.set(item.n, item);
  return {
    ...incoming, next: Math.max(previous?.next ?? 0, incoming.next),
    activity: [...lines.values()].sort((a, b) => a.n - b.n), capped: incoming.capped || !!previous?.capped,
  };
}

export const launcherId = (row: Pick<SessionRow, 'parent_id'>) => row.parent_id && row.parent_id !== 'unscoped' ? row.parent_id : '';
export function shortId(id: string, ids: string[]) {
  let length = 8;
  while (length < id.length && ids.some(other => other !== id && other.startsWith(id.slice(0, length)))) length++;
  return id.slice(0, length);
}
export function conversations(rows: SessionRow[]) {
  const groups = new Map<string, SessionRow[]>();
  for (const row of rows) {
    const id = launcherId(row);
    groups.set(id, [...groups.get(id) ?? [], row]);
  }
  return [...groups].map(([id, workers]) => {
    workers.sort((a, b) => b.created_at - a.created_at || a.session_id.localeCompare(b.session_id));
    const named = workers.find(row => row.owner?.trim()), newest = workers[0]!;
    const suffix = ` · ${id.slice(0, 6)}`, fallback = newest.owner_label;
    const label = named?.owner?.trim() || (fallback.endsWith(suffix) ? fallback.slice(0, -suffix.length) : fallback);
    return { id, label: id ? label : 'Unidentified launcher', host: newest.host, workers,
      short: shortId(id, [...groups.keys()]) };
  }).sort((a, b) => Number(b.workers.some(live)) - Number(a.workers.some(live))
    || b.workers[0]!.created_at - a.workers[0]!.created_at || a.id.localeCompare(b.id));
}
