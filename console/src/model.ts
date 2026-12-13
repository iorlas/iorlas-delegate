import type { Activity, Issue, Session, SessionRow } from './types';
export const live = (row: SessionRow) => ['running', 'launching', 'queued', 'verifying'].includes(row.state);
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
const launcherId = (row: Pick<SessionRow, 'parent_id'>) => row.parent_id && row.parent_id !== 'unscoped' ? row.parent_id : '';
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
    const title = workers.find(row => row.launcher_name)?.launcher_name || (id ? label : 'Unidentified launcher');
    return { id, label: title, host: newest.host, workers,
      short: shortId(id, [...groups.keys()]),
      at: Math.max(...(workers.some(live) ? workers.filter(live).map(start) : workers.map(row => end(row, 0)))) };
  }).sort((a, b) => Number(b.workers.some(live)) - Number(a.workers.some(live))
    || b.at - a.at || a.id.localeCompare(b.id));
}
export const recent = (row: SessionRow, now: number) => !live(row) && end(row, now) >= now - 86400 && end(row, now) <= now;
// One worker, one attention decision; command failures alone do not imply a failed worker.
export function attention(row: SessionRow, now: number, issues: Issue[] = [], opened: string[] = []) {
  const denied = issues.some(issue => issue.session === row.session_id && issue.kind === 'denied');
  const silence = live(row) && row.last_activity_at != null && now - row.last_activity_at >= 60
    ? now - row.last_activity_at : 0;
  const died = ['failed', 'interrupted', 'unknown'].includes(row.state);
  const problem = live(row) ? denied || silence > 0 : died || row.state === 'done' && denied;
  const review = problem && (live(row) || recent(row, now) && !opened.includes(row.session_id));
  return { denied, silence, problem, review, tier: review ? live(row) ? 0 : died ? 1 : 2 : live(row) ? 3 : 4 };
}
export const compactTime = (seconds: number) => seconds < 1 ? '<1s'
  : seconds < 60 ? `${Math.round(seconds)}s` : seconds < 3600 ? `${Math.round(seconds / 60)}m`
    : `${Math.round(seconds / 3600)}h`;
