import { useEffect, useState } from 'react';

const KEY = 'delegate.opened';
export function readOpened(): string[] {
  try {
    const value: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]');
    return Array.isArray(value) ? value.filter((v): v is string => typeof v === 'string') : [];
  } catch {
    return [];
  }
}
export function markOpened(id: string) {
  const ids = [...new Set([...readOpened(), id])].slice(-2000);
  try {
    localStorage.setItem(KEY, JSON.stringify(ids));
  } catch {
    /* still remembered in this tab */
  }
  return ids;
}
export function useOpened() {
  const [opened, setOpened] = useState(readOpened);
  useEffect(() => {
    const update = (e: StorageEvent) => {
      if (e.key === KEY || e.key === null) setOpened(readOpened());
    };
    addEventListener('storage', update);
    return () => removeEventListener('storage', update);
  }, []);
  return { opened, mark: (id: string) => setOpened((previous) => [...new Set([...previous, ...markOpened(id)])]) };
}
