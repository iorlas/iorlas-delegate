import { useEffect, useState } from 'react';
import { Icon } from '../icons';
export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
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
    <span className="copy-control">
      <button
        type="button"
        className="min-h-7! px-2! py-0.5! text-[11px]! [&_.icon]:mr-0!"
        onClick={copy}
        aria-label={label}
        title={label}
      >
        <Icon name="copy" />
      </button>
      <span role="status">{status}</span>
    </span>
  );
}
