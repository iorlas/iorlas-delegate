import { useEffect, useRef, useState } from 'react';
import { live, attention } from './model';
import { sessionTitle, stateLabel } from './humanize';
import type { Session, SessionRow, Overview } from './types';
export function favicon(state: 'idle' | 'notes' | 'disconnected') {
  const color = getComputedStyle(document.documentElement).getPropertyValue(state === 'idle' ? '--dim' : '--warn').trim();
  return 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">`
    + `<text x="12" y="19" text-anchor="middle" font-size="22" fill="${color}">`
    + `${state === 'idle' ? '−' : state === 'notes' ? '!' : '≠'}</text></svg>`);
}
export function useTabState(need: number, disconnected = false) {
  useEffect(() => {
    const update = () => {
      document.title = `${need ? `(${need}) ` : ''}Delegate`;
      const icon = document.getElementById('favicon') as HTMLLinkElement | null;
      if (icon) icon.href = favicon(need ? 'notes' : disconnected ? 'disconnected' : 'idle');
    };
    update();
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => observer.disconnect();
  }, [need, disconnected]);
}
const preference = 'delegate.watch.notify';
const sent = new Set<string>();
export async function notifyCompletion(session: SessionRow, transition = 'finished') {
  if (!('Notification' in window) || Notification.permission !== 'granted') return;
  const deliver = () => {
    const key = `delegate.watch.notified.${session.session_id}.${transition}`;
    if (sent.has(key)) return;
    try {
      if (localStorage.getItem(key)) return;
      localStorage.setItem(key, '1');
    } catch { /* tab-local deduplication when storage is unavailable */ }
    sent.add(key);
    try { new Notification(`${transition.startsWith('need') ? 'Need you' : stateLabel(session)} · ${sessionTitle(session)}`,
      { tag: key }); }
    catch { /* some browsers expose the API without supporting desktop delivery */ }
  };
  if (navigator.locks) await navigator.locks.request(preference, deliver);
  else deliver();
}
export function useFleetNotifications(data?: Overview, opened: string[] = []) {
  const [enabled, setEnabled] = useState(() => {
    try { return localStorage.getItem(preference) === 'true'; } catch { return false; }
  });
  const [notice, setNotice] = useState('');
  useEffect(() => {
    const sync = (event: StorageEvent) => {
      if (event.key === preference || event.key === null) setEnabled(localStorage.getItem(preference) === 'true');
    };
    addEventListener('storage', sync); return () => removeEventListener('storage', sync);
  }, []);
  async function toggle() {
    let next = !enabled;
    if (next) {
      try { next = 'Notification' in window && await Notification.requestPermission() === 'granted'; }
      catch { next = false; }
    }
    setEnabled(next); setNotice(next || enabled ? '' : 'Browser notifications are unavailable or permission was denied.');
    try { localStorage.setItem(preference, String(next)); } catch { /* optional preference */ }
  }
  const initialized = useRef(false), previous = useRef(new Map<string, { need: boolean; live: boolean }>());
  useEffect(() => {
    if (!data) return;
    for (const row of data.rows) {
      const need = attention(row, data.now, data.issues, opened).review, before = previous.current.get(row.session_id);
      if (initialized.current && enabled) {
        if (!before?.need && need) void notifyCompletion(row, `need-${row.state}-${row.last_activity_at ?? row.created_at}`);
        if ((!before || before.live) && !live(row)) void notifyCompletion(row);
      }
      previous.current.set(row.session_id, { need, live: live(row) });
    }
    initialized.current = true;
  }, [data, opened, enabled]);
  return { enabled, notice, toggle };
}
export function useActivityArrival(session: Session, disconnected: boolean) {
  const [reduced, setReduced] = useState(() => window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ?? false);
  const previous = useRef(session.next);
  const [arrival, setArrival] = useState(-1);
  useEffect(() => {
    const query = window.matchMedia?.('(prefers-reduced-motion: reduce)');
    const update = () => setReduced(query?.matches ?? false);
    query?.addEventListener('change', update); return () => query?.removeEventListener('change', update);
  }, []);
// biome-ignore lint/correctness/useExhaustiveDependencies: Keep current effect scheduling.
  useEffect(() => {
    const before = previous.current;
    previous.current = session.next;
    const received = session.activity.some(item => item.n >= before);
    if (session.next <= before || !received || !live(session) || disconnected || reduced || document.hidden) {
      setArrival(-1); return;
    }
    setArrival(before);
    const timer = setTimeout(() => setArrival(-1), 900);
    return () => clearTimeout(timer);
  }, [session.next, session.state, disconnected, reduced]);
  return !disconnected && live(session) && !reduced ? arrival : -1;
}
