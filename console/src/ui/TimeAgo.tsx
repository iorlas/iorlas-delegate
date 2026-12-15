import { age, exactTime } from '../humanize';
export function TimeAgo({ at, now }: { at: number; now: number }) {
  return <time dateTime={new Date(at * 1000).toISOString()} title={exactTime(at)}>{age(at, now)}</time>;
}
