import {
  Check, CircleDashed, LoaderCircle, Clock, ShieldBan, CircleX, ChevronDown, ChevronRight, Info, Copy, ExternalLink,
  Square, TriangleAlert, X,
} from 'lucide-react';
const icons = {
  launching: CircleDashed, running: LoaderCircle, queued: Clock, verifying: LoaderCircle, done: Check, failed: CircleX,
  stopped: Square, interrupted: CircleX, unknown: CircleX,
  quiet: Clock, denied: ShieldBan, terminal: X, info: Info, expanded: ChevronDown, collapsed: ChevronRight,
  warning: TriangleAlert, copy: Copy, external: ExternalLink,
} as const;
export type IconName = keyof typeof icons;
export function Icon({ name, label }: { name: IconName; label?: string }) {
  const Glyph = icons[name];
  return <Glyph className="icon" size={16} strokeWidth={1.75} role={label ? 'img' : undefined}
    aria-label={label} aria-hidden={label ? undefined : true}/>;
}
