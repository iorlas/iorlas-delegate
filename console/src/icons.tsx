import type { Activity, Issue, SessionRow } from './types';

const paths = {
  running: 'M12 3a9 9 0 1 0 9 9M12 7v5l3 2',
  done: 'm5 12 4 4L19 6',
  failed: 'm6 6 12 12M6 18 18 6',
  stopped: 'M5 5h14v14H5z',
  interrupted: 'M8 4v16M16 4v16',
  unknown: 'M9 8a3 3 0 1 1 5 2c-2 1-2 2-2 4M12 18h.01',
  model: 'M5 5h14v14H5zM9 9h6v6H9zM9 2v3M15 2v3M9 19v3M15 19v3',
  shell: 'm4 6 6 6-6 6M13 18h7',
  edit: 'm5 15-1 5 5-1L20 8l-4-4zM13 7l4 4',
  read: 'M5 3h10l4 4v14H5zM14 3v5h5M8 12h8M8 16h8',
  search: 'M16 16l5 5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0',
  quiet: 'M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18M12 7v5l3 2',
  denied: 'm12 2 8 4v6c0 5-8 10-8 10S4 17 4 12V6zM8 8l8 8M16 8l-8 8',
  warning: 'm12 3 10 18H2zM12 9v5M12 17h.01',
  limit: 'M4 18a9 9 0 1 1 16 0M12 14l5-6M12 17h.01',
  spawns: 'M6 3v12h12V3M12 15v6M3 3h6M15 3h6M9 21h6',
  copy: 'M8 8h13v13H8zM16 8V3H3v13h5',
  stop: 'M5 5h14v14H5z',
  external: 'M14 3h7v7M21 3l-11 11M10 3H3v18h18v-7',
  overview: 'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
  spend: 'M4 3v18h17M8 16v-5M13 16V6M18 16V9',
} as const;
export type IconName = keyof typeof paths;
export function Icon({ name, label }: { name: IconName; label?: string }) {
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7"
    strokeLinecap="round" strokeLinejoin="round" focusable="false" role={label ? 'img' : undefined}
    aria-label={label} aria-hidden={label ? undefined : true}><path d={paths[name]}/></svg>;
}
export const stateIcon = (state: SessionRow['state']): IconName => state === 'launching' ? 'running' : state;
export const issueIcon = (kind: Issue['kind']): IconName =>
  kind === 'failing' || kind === 'crashed' || kind === 'expensive' ? 'warning' : kind;
// Presentation hints only; outcome classification always comes from the recorded reason.
export function commandIcon(item: Activity): IconName {
  if (/^(apply_patch|edit|write|str_replace)\b/i.test(item.t)) return 'edit';
  if (/^(cat|head|tail|read|sed)\b/i.test(item.t)) return 'read';
  if (/^(rg|grep|find|search)\b/i.test(item.t)) return 'search';
  return 'shell';
}
