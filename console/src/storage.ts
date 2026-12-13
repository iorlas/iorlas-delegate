import { useEffect, useState } from 'react';
import { end, live } from './model';
import type { SessionRow } from './types';
const KEY = 'delegate.opened';
export function readOpened(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(value) ? value.filter((v): v is string => typeof v === 'string') : [];
  } catch { return []; }
}
export function markOpened(...ids: string[]) {
  const saved = [...new Set([...readOpened(), ...ids])].slice(-2000);
  try { localStorage.setItem(KEY, JSON.stringify(saved)); } catch { /* still remembered in this tab */ }
  return saved;
}
export function useOpened(rows: SessionRow[] = []) {
  const [since] = useSaved('baseline', String(Date.now() / 1000)), [opened, setOpened] = useState(readOpened);
  useEffect(() => {
    const update = (e: StorageEvent) => { if (e.key === KEY || e.key === null) setOpened(readOpened()); };
    addEventListener('storage', update); return () => removeEventListener('storage', update);
  }, []);
  return { opened: [...opened, ...rows.filter(row => !live(row) && end(row, 0) <= Number(since)).map(row => row.session_id)],
    mark: (ids: string | string[]) => setOpened(previous => [...new Set([...previous, ...markOpened(...[ids].flat())])]) };
}
export function useSaved(name: string, fallback: string) {
  const [value, set] = useState(() => {
    try { return localStorage.getItem(`delegate.${name}`) ?? fallback; } catch { return fallback; }
  });
  useEffect(() => {
    try { localStorage.setItem(`delegate.${name}`, value); } catch { /* optional preference */ }
  }, [name, value]);
  return [value, set] as const;
}
