import type { SessionRow } from '../types';
import { Icon, stateIcon } from '../icons';
import { stateLabel } from '../humanize';
export function StatusPill({ row }: { row: SessionRow }) {
  const notes = row.state === 'done' && row.problems.length ? 'state-problems' : '';
  return <span className={`state state-${row.state} ${notes}`} title={row.state}>
    <Icon name={stateIcon(row.state)}/>{stateLabel(row)}
  </span>;
}
