import {
  Eye, Bell, Check, Clock, Copy, ExternalLink, FileText,
  Pause, Square, Terminal, TriangleAlert, CircleHelp, X,
} from 'lucide-react';
import type { SessionRow } from './types';

const icons = {
  running: Clock, done: Check, failed: X, stopped: Square, interrupted: Pause, unknown: CircleHelp,
  shell: Terminal, read: FileText, quiet: Clock,
  warning: TriangleAlert, copy: Copy, stop: Square, external: ExternalLink,
  watch: Eye, notification: Bell,
} as const;
export type IconName = keyof typeof icons;
export function Icon({ name, label }: { name: IconName; label?: string }) {
  const Glyph = icons[name];
  return <Glyph className="icon" size={16} strokeWidth={1.75} focusable="false" role={label ? 'img' : undefined}
    aria-label={label} aria-hidden={label ? undefined : true}/>;
}
export const stateIcon = (state: SessionRow['state']): IconName => state === 'launching' ? 'running' : state;
