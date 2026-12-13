import { useEffect, useRef, useState } from 'react';
import { live } from './model';
import { sessionTitle, stateLabel, stateTone } from './humanize';
import type { Session } from './types';

export function favicon(state: Session['state'] | 'idle' | 'notes' | 'disconnected') {
  const row = { state: state === 'idle' ? 'stopped' : state === 'notes' ? 'done' : state === 'disconnected' ? 'unknown' : state,
    problems: state === 'notes' ? ['notes'] : [] } as Session;
  const css = getComputedStyle(document.documentElement);
  const marks = { idle: '−', running: '◷', launching: '◷', done: '✓', failed: '×', stopped: '■',
    interrupted: 'Ⅱ', unknown: '?', notes: '!', disconnected: '≠' };
  return 'data:image/svg+xml,' + encodeURIComponent(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">`
    + `<text x="12" y="19" text-anchor="middle" font-size="22" fill="${css.getPropertyValue(`--${stateTone(row)}`).trim()}">`
    + `${marks[state]}</text></svg>`);
}
export function useTabState(running: number, session?: Session, disconnected = false) {
  useEffect(() => {
    const update = () => {
      document.title = session ? `${disconnected ? 'Disconnected · ' : ''}${stateLabel(session)} · ${sessionTitle(session)}`
        : `${running ? `(${running} running) ` : ''}Delegate`;
      const state = disconnected ? 'disconnected' : session ? session.state === 'done' && session.problems.length ? 'notes'
        : session.state : running ? 'running' : 'idle';
      const icon = document.getElementById('favicon') as HTMLLinkElement | null;
      if (icon) icon.href = favicon(state);
    };
    update();
    const observer = new MutationObserver(update);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
    return () => observer.disconnect();
  }, [running, session, disconnected]);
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
    } catch { /* tab-local deduplication when storage is unavailable */ }
    sent.add(key);
    try { new Notification(`${stateLabel(session)} · ${sessionTitle(session)}`, { tag: key }); }
    catch { /* some browsers expose the API without supporting desktop delivery */ }
  };
  if (navigator.locks) await navigator.locks.request('delegate.watch.notify', deliver);
  else deliver();
}
export function useCompletionNotification(session: Session) {
  const [enabled, setEnabled] = useState(() => {
    try { return localStorage.getItem(preference) === 'true'; } catch { return false; }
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
