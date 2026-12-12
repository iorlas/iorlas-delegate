import type { SessionRow } from '../types';
import { Icon, stateIcon } from '../icons';
import { stateLabel } from '../humanize';
export function StatusPill({ row }: { row: SessionRow }) {
  const colour = row.state === 'running' || row.state === 'launching' ? 'text-primary'
    : row.state === 'failed' ? 'text-destructive' : row.state === 'done' && !row.problems.length ? 'text-success' : 'text-warning';
  return <span className={`inline-flex items-center gap-1 text-[12px]/4 font-medium [&_.icon]:mr-0 ${colour}`} title={row.state}>
    <Icon name={stateIcon(row.state)}/>{stateLabel(row)}
  </span>;
}
