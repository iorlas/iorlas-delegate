export const styles = {
  meta: 'text-xs text-dim',
  panel: 'rounded-lg border bg-card p-4 compact:p-3',
  notice: 'mb-4 rounded-lg border p-3 text-sm whitespace-pre-wrap wrap-anywhere',
  page: 'mx-auto w-full max-w-[1500px] px-4 pt-6 pb-12 md:p-6 lg:px-9 compact:pt-5',
  hatch:
    'inline-block h-2.5 w-4 border align-middle ' +
    'bg-[repeating-linear-gradient(135deg,transparent,transparent_3px,var(--line)_3px,var(--line)_4px)]',
  legend: 'my-3 flex flex-wrap items-center gap-x-4 gap-y-2 text-[11px] text-dim',
  center: 'm-auto max-w-[500px] px-6 py-12 text-center [&_h1]:mb-3 [&_p]:text-dim',
} as const;
