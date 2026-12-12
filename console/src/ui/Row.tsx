import type { ReactNode } from 'react';
export function Row({ icon, title, meta, trailing }: {
  icon?: ReactNode; title: ReactNode; meta?: ReactNode; trailing?: ReactNode;
}) {
  return <span className={"grid min-w-0 grid-cols-[minmax(0,1fr)_auto] items-start gap-x-3 gap-y-1 text-[14px]/5 "
    + "@min-[520px]:grid-cols-[minmax(0,2fr)_minmax(0,1.4fr)_auto_auto] [&_.icon]:mr-0"}>
    <span className="min-w-0 font-semibold">{icon} {title}</span>
    {meta && <span className={"col-start-1 row-start-2 min-w-0 text-[12px]/4 text-muted-foreground "
      + "@min-[520px]:col-auto @min-[520px]:row-auto"}>{meta}</span>}
    {trailing}
  </span>;
}
