import { useEffect, useState } from 'react';
import { Icon } from '../icons';
export function CopyButton({ text, label = 'Copy', visible = false }: {
  text: string; label?: string; visible?: boolean }) {
  const [status, setStatus] = useState('');
  useEffect(() => {
    if (!status) return;
    const timer = setTimeout(() => setStatus(''), 2500);
    return () => clearTimeout(timer);
  }, [status]);
  const copy = () => navigator.clipboard?.writeText(text).then(
    () => setStatus('Copied'), () => setStatus('Copy failed'),
  ) ?? setStatus('Copy unavailable');
  return <span className="inline-flex items-center gap-2 align-middle text-xs text-dim">
    {/* biome-ignore lint/a11y/useButtonType: Existing control is outside a form. */}<button
      className="min-h-7! px-2! py-1! text-xs!" onClick={copy} aria-label={label} title={label}>
      {visible ? label : <Icon name="copy"/>}
    </button><span role="status">{status}</span>
  </span>;
}
