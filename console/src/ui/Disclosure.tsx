import type { ComponentProps, ReactNode } from 'react';

type Props = Omit<ComponentProps<'details'>, 'title'> & { title: ReactNode; summaryLabel?: string };
export function Disclosure({ title, summaryLabel, children, ...props }: Props) {
  return (
    <details {...props}>
      <summary aria-label={summaryLabel}>{title}</summary>
      {children}
    </details>
  );
}
