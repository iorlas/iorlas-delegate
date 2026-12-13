import {
  Check, CircleDashed, LoaderCircle, Timer, ShieldBan, CircleX, ChevronDown, ChevronRight, Info, Copy, ExternalLink, Terminal,
  Pause, Square, TriangleAlert, CircleHelp,
} from 'lucide-react';
import type { SessionRow } from './types';

const icons = {
  codex: Terminal, launching: CircleDashed, running: LoaderCircle, done: Check, failed: CircleX,
  stopped: Square, interrupted: Pause, unknown: CircleHelp,
  quiet: Timer, denied: ShieldBan, terminal: Terminal, info: Info, expanded: ChevronDown, collapsed: ChevronRight,
  warning: TriangleAlert, copy: Copy, stop: Square, external: ExternalLink,
} as const;
export type IconName = keyof typeof icons;
export function Icon({ name, label }: { name: IconName; label?: string }) {
  const Glyph = icons[name];
  return <Glyph className="icon" size={16} strokeWidth={1.75} focusable="false" role={label ? 'img' : undefined}
    aria-label={label} aria-hidden={label ? undefined : true}/>;
}
export const stateIcon = (state: SessionRow['state']): IconName => state;
