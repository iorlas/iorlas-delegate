import { useEffect, useRef, useState } from 'react';
import { ApiError, api } from './api';
import { appendSession } from './model';
import type { Overview, Session } from './types';

interface PollState {
  overview?: Overview;
  session?: Session;
  disconnected: boolean;
  unknown: boolean;
  invalid: boolean;
  loading: boolean;
  lastResponseAt: number;
}
// One in-flight poll; hidden tabs abort and resume once on return.
export function startPolling(task: (signal: AbortSignal) => Promise<void>) {
  let timer: ReturnType<typeof setTimeout>;
  let controller: AbortController;
  let generation = 0;
  let disposed = false;
  const run = async () => {
    const current = ++generation;
    controller?.abort();
    controller = new AbortController();
    try {
      await task(controller.signal);
    } catch {
      /* task owns the connection notice */
    }
    if (!disposed && current === generation && document.visibilityState !== 'hidden') timer = setTimeout(run, 2000);
  };
  const visibility = () => {
    clearTimeout(timer);
    if (document.visibilityState !== 'hidden') void run();
    else {
      ++generation;
      controller?.abort();
    }
  };
  document.addEventListener('visibilitychange', visibility);
  if (document.visibilityState !== 'hidden') void run();
  return () => {
    disposed = true;
    ++generation;
    clearTimeout(timer);
    controller?.abort();
    document.removeEventListener('visibilitychange', visibility);
  };
}
export function useConsoleData(id?: string) {
  const [state, setState] = useState<PollState>(() => ({
    disconnected: false,
    unknown: false,
    invalid: false,
    loading: true,
    lastResponseAt: Date.now(),
  }));
  const overview = useRef<Overview>(undefined);
  const sessions = useRef(new Map<string, { now: number; data: Session }>());
  useEffect(() => {
    const invalid = !!id && !/^[a-f0-9]{32}$/i.test(id);
    setState((s) => ({
      ...s,
      session: id ? sessions.current.get(id)?.data : undefined,
      unknown: false,
      invalid,
      loading: !overview.current || (!!id && !sessions.current.has(id) && !invalid),
    }));
    return startPolling(async (signal) => {
      try {
        const next = await api.overview(signal);
        if (signal.aborted) return;
        if (!overview.current || next.now > overview.current.now) overview.current = next;
        let session = id ? sessions.current.get(id)?.data : undefined;
        let unknown = false;
        // Detail catches up via its line cursor after a hidden interval.
        if (id && !invalid && document.visibilityState !== 'hidden') {
          const saved = sessions.current.get(id);
          if (!saved || next.now > saved.now) {
            try {
              const detail = await api.session(id, saved?.data.next ?? 0, signal);
              if (signal.aborted) return;
              session = appendSession(saved?.data, detail);
              sessions.current.set(id, { now: next.now, data: session });
            } catch (error) {
              if (error instanceof ApiError && error.status === 404) {
                unknown = true;
                session = undefined;
                sessions.current.delete(id);
              } else throw error;
            }
          }
        }
        if (!signal.aborted)
          setState({
            overview: overview.current,
            session,
            unknown,
            invalid,
            disconnected: false,
            lastResponseAt: Date.now(),
            loading: !!id && !invalid && !unknown && !session,
          });
      } catch {
        if (!signal.aborted)
          setState((s) => ({ ...s, overview: overview.current, disconnected: true, loading: false }));
      }
    });
  }, [id]);
  return state;
}
export function useClock(serverNow?: number, frozen = false) {
  const [tick, setTick] = useState(0);
  const anchor = useRef({ server: serverNow, client: Date.now() });
  if (anchor.current.server !== serverNow) anchor.current = { server: serverNow, client: Date.now() };
  useEffect(() => {
    let timer: ReturnType<typeof setInterval> | undefined;
    const visibility = () => {
      clearInterval(timer);
      if (document.visibilityState !== 'hidden' && !frozen) {
        setTick((t) => t + 1);
        timer = setInterval(() => setTick((t) => t + 1), 1000);
      }
    };
    visibility();
    document.addEventListener('visibilitychange', visibility);
    return () => {
      clearInterval(timer);
      document.removeEventListener('visibilitychange', visibility);
    };
  }, [frozen]);
  void tick;
  return serverNow == null ? Date.now() / 1000 : serverNow + (frozen ? 0 : (Date.now() - anchor.current.client) / 1000);
}

export function useVisibility() {
  const [visible, setVisible] = useState(document.visibilityState !== 'hidden');
  useEffect(() => {
    const update = () => setVisible(document.visibilityState !== 'hidden');
    document.addEventListener('visibilitychange', update);
    return () => document.removeEventListener('visibilitychange', update);
  }, []);
  return visible;
}
