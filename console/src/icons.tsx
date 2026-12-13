import {
  Check, Clock, Copy, ExternalLink, MessageCircle, Terminal,
  Pause, Square, TriangleAlert, CircleHelp, X,
} from 'lucide-react';
import type { SessionRow } from './types';

const icons = {
  claude: MessageCircle, codex: Terminal, running: Clock, done: Check, failed: X, stopped: Square, interrupted: Pause, unknown: CircleHelp,
  quiet: Clock,
  warning: TriangleAlert, copy: Copy, stop: Square, external: ExternalLink,
} as const;
export type IconName = keyof typeof icons;
export function Icon({ name, label }: { name: IconName; label?: string }) {
  const Glyph = icons[name];
  return <Glyph className="icon" size={16} strokeWidth={1.75} focusable="false" role={label ? 'img' : undefined}
    aria-label={label} aria-hidden={label ? undefined : true}/>;
}
export const stateIcon = (state: SessionRow['state']): IconName => state === 'launching' ? 'running' : state;
