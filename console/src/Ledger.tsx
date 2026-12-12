import { useEffect, useMemo, useRef, useState } from 'react';
import { api } from './api';
import { coverage } from './geometry';
import { duration, exact, modelDisplay, plural, sessionTitle, share } from './humanize';
import { appendSession, end, live, start, steps } from './model';
import { useVisibility } from './polling';
import { styles } from './styles';
import type { Overview, Session, SessionRow } from './types';

interface Entry {
  key: string;
  title: string;
  total: number;
  observed: number;
  unobserved: number;
  commands: number;
  sessions: number;
  href?: string;
}
export function Ledger({ data }: { data: Overview }) {
  const visible = useVisibility();
  const [percent, setPercent] = useState(false);
  const [details, setDetails] = useState<Record<string, Session>>({});
  const [error, setError] = useState(false);
  const [loaded, setLoaded] = useState(0);
  const cache = useRef(new Map<string, { signature: string; data: Session }>());
  const since = data.now - 7 * 86400;
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  const rows = useMemo(() => data.rows.filter((row) => end(row, data.now) >= since && start(row) <= data.now), [data]);
  useEffect(() => {
    if (!visible) return;
    const controller = new AbortController();
    const queue = rows.filter((row) => cache.current.get(row.session_id)?.signature !== signature(row));
    setLoaded(rows.filter((row) => cache.current.has(row.session_id)).length);
    let failed = false;
    async function worker() {
      while (queue.length && !controller.signal.aborted) {
        const row = queue.shift()!;
        try {
          const previous = cache.current.get(row.session_id)?.data;
          const next = await api.session(row.session_id, previous?.next ?? 0, controller.signal);
          if (controller.signal.aborted) return;
          const session = appendSession(previous, next);
          cache.current.set(row.session_id, { signature: signature(row), data: session });
          setDetails((old) => ({ ...old, [row.session_id]: session }));
          setLoaded(rows.filter((r) => cache.current.has(r.session_id)).length);
        } catch {
          if (!controller.signal.aborted) {
            failed = true;
            setError(true);
          }
        }
      }
    }
    void Promise.all([worker(), worker(), worker()]).then(() => {
      if (!controller.signal.aborted && !failed) setError(false);
    });
    return () => controller.abort();
  }, [rows, visible]);
  const sessions: Entry[] = rows.map((row) => {
    const detail = details[row.session_id]!;
    const values = coverage(row, detail?.activity ?? [], data.now, since);
    return {
      key: row.session_id,
      title: sessionTitle(row),
      ...values,
      sessions: 1,
      commands: steps(detail?.activity ?? []).filter((i) => i.k === 'command').length,
      href: `#/session/${row.session_id}`,
    };
  });
  const models = new Map<string, Entry>();
  sessions.forEach((session, i) => {
    const row = rows[i]!,
      key = `${row.harness}/${row.actual_model || row.model}`;
    const entry = models.get(key) ?? {
      key,
      title: modelDisplay(row.actual_model || row.model, row.harness),
      total: 0,
      observed: 0,
      unobserved: 0,
      commands: 0,
      sessions: 0,
    };
    for (const field of ['total', 'observed', 'unobserved', 'commands', 'sessions'] as const)
      entry[field] += session[field]!;
    models.set(key, entry);
  });
  const modelEntries = [...models.values()].sort((a, b) => b.total - a.total);
  return (
    <div className="grid gap-3 pt-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className={styles.meta}>
          {loaded} / {plural(rows.length, 'session record')} loaded · parallel sessions add together
        </p>
        {/* biome-ignore lint/a11y/useButtonType: This control is outside a form; retain the existing markup. */}
        <button aria-pressed={percent} onClick={() => setPercent((p) => !p)}>
          {percent ? 'Show minutes' : 'Show percent'}
        </button>
      </div>
      <p className={styles.legend}>
        <span className="inline-block h-2.5 w-4 border border-dim bg-success align-middle" /> observed commands
        <span className={styles.hatch} /> unobserved
      </p>
      <div role="status">
        {error && (
          <p className={`${styles.notice} text-warning`}>
            Disconnected while loading coverage. Retrying; unloaded time remains unobserved.
          </p>
        )}
      </div>
      {rows.some((row) => details[row.session_id]?.capped) && (
        <p className={`${styles.notice} text-warning`}>
          Some recordings are capped; observed coverage is a lower bound.
        </p>
      )}
      <LedgerBars title="By model / harness" entries={modelEntries} percent={percent} />
      <LedgerBars title="By session" entries={sessions.sort((a, b) => b.total - a.total)} percent={percent} />
      {!rows.length && <p className="text-dim">No sessions in the last 7 days.</p>}
      <p className={styles.meta}>
        A command still running is observed through the current snapshot. Messages have no measured duration. Unobserved
        time does not identify what a worker was doing.
      </p>
    </div>
  );
}
function signature(row: SessionRow) {
  return (
    `${row.last_activity_at}:${row.state}:${row.commands.total}:` +
    (live(row) ? Math.floor(Date.now() / 10000) : row.ended_at)
  );
}
function LedgerBars({ title, entries, percent }: { title: string; entries: Entry[]; percent: boolean }) {
  const max = Math.max(1, ...entries.map((e) => e.total));
  return (
    <section className="grid gap-1">
      <h3>{title}</h3>
      {entries.map((entry) => {
        const scale = percent ? Math.max(entry.total, 0.0001) : max;
        const observed = (entry.observed / scale) * 1000,
          unobserved = (entry.unobserved / scale) * 1000;
        const label = `${entry.title}: ${exact(entry.observed)} observed minutes, ${exact(entry.unobserved)} unobserved minutes`;
        const observedShare = share(entry.observed, entry.total);
        const unobservedShare = share(entry.unobserved, entry.total);
        return (
          <div
            className={
              'grid grid-cols-[minmax(110px,1fr)_minmax(0,2fr)] items-center gap-3 border-b py-2 ' + 'compact:py-1'
            }
            key={entry.key}
          >
            <div className="min-w-0 text-xs wrap-anywhere [&_a]:font-medium [&_a]:no-underline">
              {entry.href ? <a href={entry.href}>{entry.title}</a> : <strong title={entry.key}>{entry.title}</strong>}
              <small className="block text-dim">
                {plural(entry.sessions, 'session')} · {plural(entry.commands, 'command sample')}
              </small>
            </div>
            <div>
              <svg
                className="block h-3 w-full"
                viewBox="0 0 1000 24"
                preserveAspectRatio="none"
                role="img"
                aria-label={label}
              >
                <rect className="observed-bar" x="0" y="0" width={observed} height="24" />
                <rect className="unobserved-bar" x={observed} y="0" width={unobserved} height="24" />
                <rect fill="url(#hatch)" x={observed} y="0" width={unobserved} height="24" />
              </svg>
              <p className={styles.meta} title={label}>
                {percent
                  ? `${observedShare} observed / ${unobservedShare} unobserved`
                  : `${duration(entry.observed * 60, '0 min')} observed / ` +
                    `${duration(entry.unobserved * 60, '0 min')} unobserved`}{' '}
                ·{duration(entry.total * 60, '0 min')} total
              </p>
            </div>
          </div>
        );
      })}
    </section>
  );
}
