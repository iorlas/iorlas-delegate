import type { ReactNode } from 'react';
export function Table({ label, children }: { label: string; children: ReactNode }) {
  return <div role="region" aria-label={label} tabIndex={0} className="min-w-0 overflow-x-auto focus-visible:outline-offset-[-3px]">
    <table className="data-table">{children}</table>
  </div>;
}
