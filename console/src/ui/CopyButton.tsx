import { useEffect, useState } from 'react';
import { Icon, type IconName } from '../icons';
export function CopyButton({ text, label = 'Copy', icon = 'copy' }: { text: string; label?: string; icon?: IconName }) {
  const [status, setStatus] = useState('');
  useEffect(() => {
    if (!status) return;
    const timer = setTimeout(() => setStatus(''), 2500);
    return () => clearTimeout(timer);
  }, [status]);
  const copy = () =>
    navigator.clipboard?.writeText(text).then(
      () => setStatus('Copied'),
      () => setStatus('Copy failed'),
    ) ?? setStatus('Copy unavailable');
  return (
    <span className="inline-flex items-center gap-2 align-middle text-[11px] text-dim">
      {/* biome-ignore lint/a11y/useButtonType: This control is outside a form; retain the existing markup. */}
      <button className="min-h-7! px-2! py-0.5! text-[11px]! " onClick={copy} aria-label={label} title={label}>
        <Icon name={icon} />
      </button>
      <span role="status">{status}</span>
    </span>
  );
}
