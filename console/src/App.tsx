import { styles } from './styles';
import { duration } from './humanize';
import { Num } from './ui/Num';
import { end } from './model';
import { TimeAgo } from './ui/TimeAgo';
import { useEffect, useRef, useState } from 'react';
import { History, QuotaLimits, SessionTree, SessionRow as WorkerRow, Swimlanes, TimelineDefinitions } from './components';
import { api } from './api';
import { live } from './model';
import { useClock, useConsoleData } from './polling';
import { useOpened } from './storage';
import { SessionView } from './SessionView';
import { Spend } from './Spend';
import type { Overview, SessionRow } from './types';
import { useTabState } from './watchSignals';
import { WatchView } from './WatchView';

function route() {
  const hash = location.hash;
  if (hash === '#/ledger') {
    location.replace('#/spend');
    return { view: 'spend' };
  }
  if (hash === '#/history') return { view: 'history' };
  if (hash === '#/spend') return { view: 'spend' };
  if (hash.startsWith('#/session/') || hash.startsWith('#/watch/')) {
    const view = hash.startsWith('#/watch/') ? 'watch' : 'session';
    try {
      const [id, query] = hash.slice(view === 'watch' ? 8 : 10).split('?');
      return { view, id: decodeURIComponent(id!), cmd: new URLSearchParams(query).get('cmd') ?? undefined };
    }
    catch { return { view, id: 'invalid' }; }
  }
  // Preserve existing links shared by the delegate tools.
  if (/^#[a-f0-9]{32}$/i.test(hash)) return { view: 'session', id: hash.slice(1) };
  return { view: 'overview' };
}
function useSaved(name: string, fallback: string) {
  const [value, set] = useState(() => {
    try { return localStorage.getItem(`delegate.${name}`) ?? fallback; } catch { return fallback; }
  });
  useEffect(() => {
    try { localStorage.setItem(`delegate.${name}`, value); } catch { /* optional preference */ }
  }, [name, value]);
  return [value, set] as const;
}
function useTheme() {
  const [theme, setTheme] = useSaved('theme', 'system');
  useEffect(() => {
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    const apply = () => { document.documentElement.dataset.theme =
      theme === 'system' ? (media?.matches ? 'dark' : 'light') : theme; };
    apply();
    media?.addEventListener('change', apply);
    return () => media?.removeEventListener('change', apply);
  }, [theme]);
  return { theme, setTheme };
}
function Preference({ label, value, options, change }: {
  label: string; value: string; options: string[]; change: (value: string) => void;
}) {
  return <label className="mb-2 flex items-center justify-between gap-2 text-xs">{label}
    <select value={value} onChange={event => change(event.target.value)}>{options.map(option =>
      <option key={option} value={option}>{option[0]!.toUpperCase() + option.slice(1)}</option>)}</select>
  </label>;
}
function Navigation({ view }: { view: string }) {
  return <nav aria-label="Console" className="destinations flex h-full items-stretch gap-6">
    {['Overview', 'History', 'Spend'].map(name => <a key={name} href={name === 'Overview' ? '#/' : `#/${name.toLowerCase()}`}
      aria-current={view === name.toLowerCase() ? 'page' : undefined}>{name}</a>)}
  </nav>;
}
export function OverviewPage({ data, running, now, opened }: {
  data: Overview; running: SessionRow[]; now: number; opened: string[];
}) {
  const review = new Set(data.issues.filter(issue => ['denied', 'crashed', 'failing', 'quiet'].includes(issue.kind)
    && running.some(row => row.session_id === issue.session)).map(issue => issue.session)).size;
  const total = running.reduce((sum, row) => sum + (row.tokens?.in ?? 0) + (row.tokens?.out ?? 0), 0);
  const unknown = running.filter(row => row.tokens?.in == null || row.tokens?.out == null).length;
  const partial = unknown > 0 || running.some(row => row.usage_incomplete);
  const recent = data.rows.filter(row => !live(row)).sort((a, b) => end(b, now) - end(a, now)).slice(0, 3);
  const reading = data.quota?.codex;
  const used = Math.max(...reading?.windows.map(w => w.used) ?? [NaN]);
  const reset = reading?.windows.map(w => w.resets_at).filter((at): at is number => at != null && at > now).sort((a,b) => a-b)[0];
  return <div className={`${styles.page} grid grid-cols-1 gap-4 compact:gap-3`}>
    <header><div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
      <h1 className="text-[32px]/10">{running.length ? `${running.length} active` : 'Nothing running'}</h1>
      {review > 0 && <span className="font-medium text-warning">{review} needs review</span>}
      <span className={`ml-auto ${styles.meta}`}>updated <TimeAgo at={data.now} now={now}/></span>
    </div>{!!running.length && <p className={styles.meta}>{partial && '≥'}<Num value={total}/> active tokens
      {unknown > 0 && ` · ${unknown} unknown`}</p>}</header>
    <section aria-label="Current workers">
      <SessionTree rows={running} parents={data.rows} now={now} opened={opened} issues={data.issues}/>
      {!data.rows.length && <p className="text-dim">Ask your agent to delegate a task.</p>}
    </section>
    {!!recent.length && <section aria-label="Recently ended"><div className="flex items-baseline justify-between">
      <h2>Recently ended</h2><a className="text-xs text-primary" href="#/history">All History →</a></div>
      {recent.map(row => <WorkerRow key={row.session_id} row={row} now={now} opened={opened} issues={data.issues}/>)}</section>}
    {!!data.rows.length && <>
      <details className={`border-t pt-3 text-xs ${used >= 80 ? 'text-warning' : ''}`}><summary>Codex headroom · {Number.isFinite(used)
        && used >= 0 && used <= 100 ? `${100 - used}% remaining (observed)` : 'unknown'}
        {reading && (now - reading.at >= 300 || reading.windows.some(w => w.resets_at != null && w.resets_at <= now)) && ' · stale'}
        {reading && <> · observed <TimeAgo at={reading.at} now={now}/></>}
        {reset && <> · next reset in {duration(reset - now)}</>}</summary>
        <QuotaLimits quota={data.quota} now={now}/><a href="#/spend">View Spend</a></details>
      <details className="border-t pt-3 text-xs"><summary>Compare timing</summary>
        <Swimlanes rows={data.rows} now={now}/></details>
    </>}
  </div>;
}

function Page({ current, state, now, running, opened, back, search }: {
  current: ReturnType<typeof route>; state: ReturnType<typeof useConsoleData>; now: number;
  running: SessionRow[]; opened: string[]; back: string; search: [string, string, (q: string, f: string) => void];
}) {
  if (state.loading && !state.session) return <div className={styles.center}><p>Loading your sessions…</p></div>;
  if (current.view === 'session' || current.view === 'watch') {
    if (state.invalid || state.unknown) return <div className={styles.center}>
      <h1>{state.invalid ? 'Invalid session link' : 'Unknown session'}</h1>
      <p>It may have been removed. <a href="#/">Back to overview</a></p>
    </div>;
    if (state.session?.session_id === current.id && state.session && state.overview) return current.view === 'watch'
      ? <WatchView key={current.id} session={state.session} now={now} disconnected={state.disconnected}/> : <SessionView
      key={current.id} session={state.session} overview={state.overview} now={now}
      disconnected={state.disconnected} commandTarget={current.cmd} back={back}/>;
    return <div className={styles.center}><h1>Session unavailable</h1><p>Waiting for the server to reconnect.</p></div>;
  }
  if (!state.overview) return <div className={styles.center}>
    <h1>Waiting for delegate</h1><p>The console will reconnect automatically.</p>
  </div>;
  return current.view === 'history'
    ? <History rows={state.overview.rows} omitted={state.overview.history_omitted} now={now} opened={opened}
      issues={state.overview.issues} search={search}/> : current.view === 'spend' ? <Spend overview={state.overview}/>
    : <OverviewPage data={state.overview} running={running} now={now} opened={opened}/>;
}
export default function App() {
  const [current, setRoute] = useState(route);
  const [search, setSearch] = useState(['', 'All']);
  const theme = useTheme();
  const [density, setDensity] = useSaved('density', 'comfortable');
  useEffect(() => { document.documentElement.dataset.density = density; }, [density]);
  const state = useConsoleData(current.id);
  const now = useClock(state.overview?.now, state.disconnected);
  const wallNow = useClock();
  const { opened, mark } = useOpened();
  const origin = useRef('#/');
  const main = useRef<HTMLElement>(null);
  const saved = useRef(new Map<string, { scroll: number; focus: string }>());
  const [version, setVersion] = useState<string>();
// biome-ignore lint/correctness/useExhaustiveDependencies: Keep current effect scheduling.
  useEffect(() => {
    const controller = new AbortController();
    void api.ping(controller.signal).then(ping => {
      if (!controller.signal.aborted) setVersion(ping.version);
    }).catch(() => { /* version stays unknown until the server is reachable */ });
    return () => controller.abort();
  }, [state.disconnected]);
  useEffect(() => {
    const onHash = () => { setRoute(route()); };
    addEventListener('hashchange', onHash);
    return () => removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    if (current.id && state.session?.session_id === current.id && !document.hidden && !opened.includes(current.id)) mark(current.id);
  }, [state.session, current.id, opened, mark]);
  const running = state.overview?.rows.filter(live) ?? [];
  useTabState(running.length, current.view === 'watch' ? state.session : undefined, state.disconnected);
  const settings = <details className="settings relative text-xs"><summary className="py-3">Settings</summary>
    <div className="absolute right-0 z-20 w-[240px] border bg-muted p-4 shadow-lg">
      <Preference label="Theme" value={theme.theme} change={theme.setTheme} options={['system', 'light', 'dark']}/>
      <Preference label="Density" value={density} change={setDensity} options={['comfortable', 'compact']}/>
      <small>{version ? `v${version}` : 'Version unknown'}</small>
    </div></details>;
  const list = ['overview', 'history', 'spend'].includes(current.view);
  useEffect(() => {
    if (state.loading) return;
    const position = saved.current.get(current.view);
    if (position && main.current) {
      main.current.scrollTop = position.scroll;
      main.current.querySelector<HTMLAnchorElement>(`a[href="${position.focus}"]`)?.focus({ preventScroll: true });
    }
  }, [current.view, state.loading]);
  return <>
    {/* biome-ignore lint/a11y/useValidAnchor: Existing hash navigation. */}<a className="fixed -top-25 left-4 z-10 bg-card p-3 focus:top-2"
      href="#main"
      onClick={e => { e.preventDefault(); document.getElementById('main')?.focus(); }}>
      Skip to content
    </a>
    <span className="sr-only" aria-live="polite">{state.disconnected ? 'Connection lost.' : 'Connected.'}</span>
    <TimelineDefinitions/>
    <div className="flex h-dvh min-h-[400px] flex-col">
      {current.view !== 'watch' && <header
        className={`topbar h-[52px] shrink-0 border-b ${current.view === 'overview' ? 'phone-overview' : ''}`}>
        <div className="mx-auto flex h-full max-w-[1200px] items-center gap-6 px-6 lg:px-8">
          <span className="font-semibold">Delegate</span><Navigation view={current.view}/>
          <a className="ml-auto text-xs" href="#/">{running.length} active</a>
          {state.disconnected && <span className="text-xs text-warning">Disconnected</span>}{settings}
        </div></header>}
      <main ref={main} id="main" tabIndex={-1}
        onClickCapture={event => {
          const link = (event.target as Element).closest('a');
          if (list && link?.hash.startsWith('#/session/')) {
            origin.current = location.hash || '#/';
            saved.current.set(current.view, { scroll: main.current?.scrollTop ?? 0, focus: link.hash });
          }
        }} className="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto">
        <div className="empty:hidden" role="status"
          aria-live="off">{state.disconnected && <p className="border-b bg-muted px-4 py-3 text-sm text-warning">
          Connection lost. Last response {duration(Math.max(.001, wallNow - state.lastResponseAt / 1000))} ago.
          Showing the last known data. Retrying every 2 seconds while this tab is visible.
        </p>}</div>
        <Page current={current} state={state} now={now} running={running} opened={opened} back={origin.current}
          search={[search[0]!, search[1]!, (q, f) => setSearch([q, f])]}/>
      </main>
      {list && <div className="bottomnav shrink-0 border-t px-4"><Navigation view={current.view}/></div>}
    </div>
  </>;
}
