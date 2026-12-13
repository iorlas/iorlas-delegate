import type { SessionRow } from '../types';
import { Icon, stateIcon } from '../icons';
import { stateLabel } from '../humanize';
export function StatusPill({ row }: { row: SessionRow }) {
  const colour = row.state === 'running' || row.state === 'launching' ? 'text-primary'
    : row.state === 'failed' ? 'text-destructive' : row.state === 'done' && !row.problems.length ? 'text-ink [&_svg]:text-success'
    : row.state === 'stopped' ? 'text-ink' : 'text-warning';
  return <span className={`inline-flex items-center gap-1 text-xs font-medium  ${colour}`} title={row.state}>
    <Icon name={row.state === 'done' && row.problems.length ? 'warning' : stateIcon(row.state)}/>{stateLabel(row)}
  </span>;
}
