import type { ReactNode } from 'react';
export function Table({ label, children }: { label: string; children: ReactNode }) {
  return (
    /* biome-ignore lint/a11y/useSemanticElements: Keep the explicit role and existing layout. */
    <div
      role="region"
      aria-label={label}
      // biome-ignore lint/a11y/noNoninteractiveTabindex: The scroll region must remain keyboard focusable.
      tabIndex={0}
      className="min-w-0 overflow-x-auto focus-visible:outline-offset-[-3px]"
    >
      <table
        className={
          'w-full border-collapse text-sm [&_caption]:py-2 [&_caption]:text-left ' +
          '[&_caption]:font-semibold [&_tr]:border-b cell:p-2 cell:text-right ' +
          'cell:whitespace-nowrap compact:cell:py-1 first-cell:sticky first-cell:left-0 ' +
          'first-cell:z-1 first-cell:bg-canvas first-cell:text-left first-cell:whitespace-normal ' +
          'first-cell:min-w-[140px] first-cell:max-w-[180px] first-cell:wrap-anywhere ' +
          '[&_button]:border-0 [&_button]:bg-transparent [&_button]:px-0 [&_button]:text-sm'
        }
      >
        {children}
      </table>
    </div>
  );
}
