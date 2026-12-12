import { stateLabel } from '../humanize';
import { Icon, stateIcon } from '../icons';
import type { SessionRow } from '../types';
export function StatusPill({ row }: { row: SessionRow }) {
  const notes = row.state === 'done' && row.problems.length ? 'state-problems' : '';
  return (
    <span className={`state state-${row.state} ${notes}`} title={row.state}>
      <Icon name={stateIcon(row.state)} />
      {stateLabel(row)}
    </span>
  );
}
