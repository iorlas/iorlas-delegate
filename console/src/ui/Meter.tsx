import { exact, percentage } from '../humanize';
export function Meter({ label, value, max = 100, remaining = false }: {
  label: string; value: number | undefined; max?: number; remaining?: boolean;
}) {
  return <progress className="my-2 block h-[5px] w-full border-0 bg-border accent-current" aria-label={label} max={max} value={value}
    aria-valuetext={value == null ? 'Unavailable' : `${percentage(value / max * 100)} ${remaining ? 'remaining' : 'used'}`}
    title={`${exact(value)} of ${exact(max)}`}/>;
}
