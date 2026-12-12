import { useEffect, useState } from 'react';
import { Icon } from '../icons';
export function CopyButton({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [status, setStatus] = useState('');
  useEffect(() => {
    if (!status) return;
    const timer = setTimeout(() => setStatus(''), 2500);
    return () => clearTimeout(timer);
  }, [status]);
  const copy = () => navigator.clipboard?.writeText(text).then(
    () => setStatus('Copied'), () => setStatus('Copy failed'),
  ) ?? setStatus('Copy unavailable');
  return <span className="copy-control">
    <button onClick={copy}><Icon name="copy"/>{label}</button><span role="status">{status}</span>
  </span>;
}
