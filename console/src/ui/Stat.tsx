import type { ReactNode } from 'react';
export function Stat({ label, value, hint, title }: { label: ReactNode; value: ReactNode; hint?: ReactNode; title?: string }) {
  return <div className="speed-tile" title={title}>
    <span className="meta">{label}</span><strong>{value}</strong>{hint && <small>{hint}</small>}
  </div>;
}
