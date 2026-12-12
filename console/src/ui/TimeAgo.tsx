import { age, exactTime } from '../humanize';
import { useClock } from '../polling';
export function TimeAgo({ at, now, frozen = false }: { at: number; now?: number; frozen?: boolean }) {
  const clock = useClock(undefined, frozen || now != null);
  return (
    <time dateTime={new Date(at * 1000).toISOString()} title={exactTime(at)}>
      {age(at, now ?? clock)}
    </time>
  );
}
