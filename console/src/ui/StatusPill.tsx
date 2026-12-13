import type { SessionRow } from '../types';
import { Icon, stateIcon } from '../icons';
import { stateLabel, stateTone } from '../humanize';
export function StatusPill({ row }: { row: SessionRow }) {
  const colour = { accent: 'text-primary', bad: 'text-destructive', ok: 'text-ink [&_svg]:text-success',
    dim: 'text-ink', warn: 'text-warning' }[stateTone(row)];
  return <span className={`inline-flex items-center gap-1 text-xs font-medium  ${colour}`} title={row.state}>
    <Icon name={row.state === 'done' && row.problems.length ? 'warning' : stateIcon(row.state)}/>{stateLabel(row)}
  </span>;
}
