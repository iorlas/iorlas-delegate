export function Range({ label, value, options, onChange }: {
  label: string; value: number; options: [number, string][]; onChange: (value: number) => void;
}) {
  return /* biome-ignore lint/a11y/useSemanticElements: Keep existing role and layout. */ <div role="group" aria-label={label}
    className="flex shrink-0 gap-1">
    {options.map(([number, text]) => /* biome-ignore lint/a11y/useButtonType: Existing control is outside a form. */ <button key={number}
      aria-pressed={value === number}
      className={`px-2 py-0.5 text-xs ${value === number ? 'border-primary bg-muted text-primary' : ''}`}
      onClick={() => onChange(number)}>{text}</button>)}
  </div>;
}
