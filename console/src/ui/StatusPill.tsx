import { stateLabel } from '../humanize';
import { Icon, stateIcon } from '../icons';
import type { SessionRow } from '../types';
export function StatusPill({ row }: { row: SessionRow }) {
  const colour =
    row.state === 'running' || row.state === 'launching'
      ? 'text-primary'
      : row.state === 'failed'
        ? 'text-destructive'
        : row.state === 'done' && !row.problems.length
          ? 'text-success'
          : 'text-warning';
  return (
    <span className={`inline-flex items-center gap-1 text-xs font-medium  ${colour}`} title={row.state}>
      <Icon name={stateIcon(row.state)} />
      {stateLabel(row)}
    </span>
  );
}
