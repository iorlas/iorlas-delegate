import { exact, number } from '../humanize';
export function Num({ value, compact = true }: { value: number | null; compact?: boolean }) {
  return <span title={exact(value)}>{number(value, undefined, compact)}</span>;
}
