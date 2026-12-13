import {
  Eye, Bell, ChartColumn, Check, Clock, Copy, ExternalLink, FileText, Gauge, GitFork, LayoutGrid,
  Pause, ShieldX, Square, Terminal, TriangleAlert, CircleHelp, X,
} from 'lucide-react';
import type { Issue, SessionRow } from './types';

const icons = {
  running: Clock, done: Check, failed: X, stopped: Square, interrupted: Pause, unknown: CircleHelp,
  shell: Terminal, read: FileText, quiet: Clock, denied: ShieldX,
  warning: TriangleAlert, limit: Gauge, spawns: GitFork, copy: Copy, stop: Square, external: ExternalLink,
  watch: Eye, overview: LayoutGrid, spend: ChartColumn, notification: Bell,
} as const;
export type IconName = keyof typeof icons;
export function Icon({ name, label }: { name: IconName; label?: string }) {
  const Glyph = icons[name];
  return <Glyph className="icon" size={16} strokeWidth={1.75} focusable="false" role={label ? 'img' : undefined}
    aria-label={label} aria-hidden={label ? undefined : true}/>;
}
export const stateIcon = (state: SessionRow['state']): IconName => state === 'launching' ? 'running' : state;
export const issueIcon = (kind: Issue['kind']): IconName =>
  kind === 'failing' || kind === 'crashed' || kind === 'expensive' ? 'warning' : kind;
