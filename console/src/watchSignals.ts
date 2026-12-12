import { useEffect, useRef, useState } from 'react';
import { sessionTitle, stateWord } from './humanize';
import { live } from './model';
import type { Session } from './types';

export function favicon(state: 'idle' | 'working' | 'done' | 'failed') {
  const colors = { idle: '#64748b', working: '#2563eb', done: '#15803d', failed: '#b91c1c' };
  const paths = { idle: 'M8 12h8', working: 'M12 6v6l4 2', done: 'm6 12 4 4 8-8', failed: 'm8 8 8 8m0-8-8 8' };
  return (
    'data:image/svg+xml,' +
    encodeURIComponent(
      `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">` +
        `<circle cx="12" cy="12" r="11" fill="${colors[state]}"/>` +
        `<path d="${paths[state]}" fill="none" stroke="white" stroke-width="2"/></svg>`,
    )
  );
}
export function useTabState(running: number, session?: Session, disconnected = false) {
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  useEffect(() => {
    document.title = session
      ? `${disconnected ? 'Disconnected · ' : ''}${stateWord(session.state)} · ${sessionTitle(session)}`
      : `${running ? `(${running} running) ` : ''}Delegate`;
    const state = disconnected
      ? 'idle'
      : session
        ? live(session)
          ? 'working'
          : session.state === 'done'
            ? 'done'
            : 'failed'
        : running
          ? 'working'
          : 'idle';
    const icon = document.getElementById('favicon') as HTMLLinkElement | null;
    if (icon) icon.href = favicon(state);
  }, [running, session?.state, session?.title, disconnected]);
}
const preference = 'delegate.watch.notify';
const sent = new Set<string>();
export async function notifyCompletion(session: Session) {
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  const deliver = () => {
    const key = `delegate.watch.notified.${session.session_id}`;
    if (sent.has(key)) return;
    try {
      if (localStorage.getItem(key)) return;
      localStorage.setItem(key, '1');
    } catch {
      /* tab-local deduplication when storage is unavailable */
    }
    sent.add(key);
    try {
      new Notification(`${stateWord(session.state)} · ${sessionTitle(session)}`, { tag: key });
    } catch {
      /* some browsers expose the API without supporting desktop delivery */
    }
  };
  if (navigator.locks) await navigator.locks.request('delegate.watch.notify', deliver);
  else deliver();
}
export function useCompletionNotification(session: Session) {
  const [enabled, setEnabled] = useState(() => {
    try {
      return localStorage.getItem(preference) === 'true';
    } catch {
      return false;
    }
  });
  const [notice, setNotice] = useState('');
  const wasLive = useRef(false);
  useEffect(() => {
    if (wasLive.current && !live(session) && enabled) void notifyCompletion(session);
    wasLive.current = live(session);
  }, [session, enabled]);
  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (event.key === preference || event.key === null) setEnabled(localStorage.getItem(preference) === 'true');
    };
    addEventListener('storage', sync);
    return () => removeEventListener('storage', sync);
  }, []);
  async function toggle() {
    let next = !enabled;
    if (next) {
      try {
        next = 'Notification' in window && (await Notification.requestPermission()) === 'granted';
      } catch {
        next = false;
      }
    }
    setEnabled(next);
    setNotice(next || enabled ? '' : 'Browser notifications are unavailable or permission was denied.');
    try {
      localStorage.setItem(preference, String(next));
    } catch {
      /* optional preference */
    }
  }
  return { enabled, notice, toggle };
}
export function useActivityArrival(session: Session, disconnected: boolean) {
  const [reduced, setReduced] = useState(
    () => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false,
  );
  const previous = useRef(session.next);
  const [arrival, setArrival] = useState(-1);
  useEffect(() => {
    const query = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const update = () => setReduced(query?.matches ?? false);
    query?.addEventListener('change', update);
    return () => query?.removeEventListener('change', update);
  }, []);
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  useEffect(() => {
    const before = previous.current;
    previous.current = session.next;
    const received = session.activity.some((item) => item.n >= before);
    if (session.next <= before || !received || !live(session) || disconnected || reduced || document.hidden) {
      setArrival(-1);
      return;
    }
    setArrival(before);
    const timer = setTimeout(() => setArrival(-1), 900);
    return () => clearTimeout(timer);
  }, [session.next, session.state, disconnected, reduced]);
  return !disconnected && live(session) && !reduced ? arrival : -1;
}
