import {
  Bell,
  ChartColumn,
  Check,
  CircleHelp,
  Clock,
  Copy,
  Cpu,
  ExternalLink,
  Eye,
  FileText,
  Gauge,
  GitFork,
  LayoutGrid,
  LoaderCircle,
  Pause,
  Pencil,
  Search,
  ShieldX,
  Square,
  Terminal,
  TriangleAlert,
  X,
} from 'lucide-react';
import type { Activity, Issue, SessionRow } from './types';

const icons = {
  running: LoaderCircle,
  done: Check,
  failed: X,
  stopped: Square,
  interrupted: Pause,
  unknown: CircleHelp,
  model: Cpu,
  shell: Terminal,
  edit: Pencil,
  read: FileText,
  search: Search,
  quiet: Clock,
  denied: ShieldX,
  warning: TriangleAlert,
  limit: Gauge,
  spawns: GitFork,
  copy: Copy,
  stop: Square,
  external: ExternalLink,
  watch: Eye,
  overview: LayoutGrid,
  spend: ChartColumn,
  notification: Bell,
} as const;
export type IconName = keyof typeof icons;
export function Icon({ name, label }: { name: IconName; label?: string }) {
  const Glyph = icons[name];
  return (
    <Glyph
      className="icon"
      size={16}
      strokeWidth={1.7}
      focusable="false"
      role={label ? 'img' : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : true}
    />
  );
}
export const stateIcon = (state: SessionRow['state']): IconName => (state === 'launching' ? 'running' : state);
export const issueIcon = (kind: Issue['kind']): IconName =>
  kind === 'failing' || kind === 'crashed' || kind === 'expensive' ? 'warning' : kind;
// Presentation hints only; outcome classification always comes from the recorded reason.
export function commandIcon(item: Activity): IconName {
  if (/^(apply_patch|edit|write|str_replace)\b/i.test(item.t)) return 'edit';
  if (/^(cat|head|tail|read|sed)\b/i.test(item.t)) return 'read';
  if (/^(rg|grep|find|search)\b/i.test(item.t)) return 'search';
  return 'shell';
}
