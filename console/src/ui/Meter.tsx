import { exact, percentage } from '../humanize';
export function Meter({ label, value, max = 100 }: { label: string; value: number; max?: number }) {
  return (
    <progress
      aria-label={label}
      max={max}
      value={value}
      aria-valuetext={`${percentage((value / max) * 100)} used`}
      title={`${exact(value)} of ${exact(max)}`}
    />
  );
}
