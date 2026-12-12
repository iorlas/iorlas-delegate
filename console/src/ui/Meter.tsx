import { exact, percentage } from '../humanize';
export function Meter({ label, value, max = 100 }: { label: string; value: number; max?: number }) {
  return (
    <progress
      className="my-1.5 block h-[5px] w-full border-0 bg-border accent-current"
      aria-label={label}
      max={max}
      value={value}
      aria-valuetext={`${percentage((value / max) * 100)} used`}
      title={`${exact(value)} of ${exact(max)}`}
    />
  );
}
