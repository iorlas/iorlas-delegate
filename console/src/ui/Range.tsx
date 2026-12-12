export function Range({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: number;
  options: [number, string][];
  onChange: (value: number) => void;
}) {
  return (
    /* biome-ignore lint/a11y/useSemanticElements: Keep the explicit role and existing layout. */
    <div role="group" aria-label={label} className="flex shrink-0 gap-1">
      {options.map(([number, text]) => (
        /* biome-ignore lint/a11y/useButtonType: This control is outside a form; retain the existing markup. */
        <button
          key={number}
          aria-pressed={value === number}
          className={`px-2 py-0.5 text-xs ${value === number ? 'border-primary bg-muted text-primary' : ''}`}
          onClick={() => onChange(number)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}
