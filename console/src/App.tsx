import { useEffect, useState } from 'react';
import { api } from './api';
import { History, Issues, Metrics, SessionTree, Swimlanes, TimelineDefinitions } from './components';
import { duration, plural } from './humanize';
import { Icon } from './icons';
import { live } from './model';
import { useClock, useConsoleData } from './polling';
import { SessionView } from './SessionView';
import { Spend } from './Spend';
import { useOpened } from './storage';
import { styles } from './styles';
import type { Overview, SessionRow } from './types';
import { Empty } from './ui/Empty';
import { TimeAgo } from './ui/TimeAgo';
import { WatchView } from './WatchView';
import { useTabState } from './watchSignals';

function route() {
  const hash = location.hash;
  if (hash === '#/ledger') {
    location.replace('#/spend');
    return { view: 'spend' };
  }
  if (hash === '#/spend') return { view: 'spend' };
  if (hash.startsWith('#/session/') || hash.startsWith('#/watch/')) {
    const view = hash.startsWith('#/watch/') ? 'watch' : 'session';
    try {
      const [id, query] = hash.slice(view === 'watch' ? 8 : 10).split('?');
      return { view, id: decodeURIComponent(id!), cmd: new URLSearchParams(query).get('cmd') ?? undefined };
    } catch {
      return { view, id: 'invalid' };
    }
  }
  // Preserve existing links shared by the delegate tools.
  if (/^#[a-f0-9]{32}$/i.test(hash)) return { view: 'session', id: hash.slice(1) };
  return { view: 'overview' };
}
function useTheme() {
  const [theme, setTheme] = useState(() => {
    try {
      return localStorage.getItem('delegate.theme') ?? 'system';
    } catch {
      return 'system';
    }
  });
  useEffect(() => {
    const media = window.matchMedia?.('(prefers-color-scheme: dark)');
    const apply = () => {
      document.documentElement.dataset.theme = theme === 'system' ? (media?.matches ? 'dark' : 'light') : theme;
    };
    apply();
    media?.addEventListener('change', apply);
    try {
      localStorage.setItem('delegate.theme', theme);
    } catch {
      /* optional preference */
    }
    return () => media?.removeEventListener('change', apply);
  }, [theme]);
  return { theme, setTheme };
}
function useDensity() {
  const [density, setDensity] = useState(() => {
    try {
      return localStorage.getItem('delegate.density') === 'compact' ? 'compact' : 'comfortable';
    } catch {
      return 'comfortable';
    }
  });
  useEffect(() => {
    document.documentElement.dataset.density = density;
    try {
      localStorage.setItem('delegate.density', density);
    } catch {
      /* optional preference */
    }
  }, [density]);
  return { density, setDensity };
}
function Density({ density, setDensity }: ReturnType<typeof useDensity>) {
  return (
    <label className="mb-2 flex items-center justify-between gap-2 text-xs [&_select]:text-xs">
      Density
      <select value={density} onChange={(event) => setDensity(event.target.value)}>
        <option value="comfortable">Comfortable</option>
        <option value="compact">Compact</option>
      </select>
    </label>
  );
}
function Theme({ theme, setTheme }: ReturnType<typeof useTheme>) {
  return (
    <label className="mb-2 flex items-center justify-between gap-2 text-xs [&_select]:text-xs">
      Theme
      <select value={theme} onChange={(e) => setTheme(e.target.value)}>
        <option value="system">System</option>
        <option value="light">Light</option>
        <option value="dark">Dark</option>
      </select>
    </label>
  );
}
function Sidebar({
  current,
  running,
  rows,
  now,
  opened,
  loading,
  theme,
  density,
  version,
  omitted,
}: {
  current: ReturnType<typeof route>;
  running: SessionRow[];
  rows: SessionRow[];
  now: number;
  opened: string[];
  loading: boolean;
  theme: ReturnType<typeof useTheme>;
  density: ReturnType<typeof useDensity>;
  version?: string;
  omitted: number;
}) {
  return (
    <aside className="flex h-full min-h-0 flex-col max-[721px]:h-auto">
      <div
        className={
          'flex items-center gap-2 px-6 pt-4 pb-2 font-serif text-[21px] font-semibold ' + 'max-[721px]:hidden'
        }
      >
        <span className="text-[32px] text-primary" aria-hidden="true">
          ✻
        </span>{' '}
        Delegate
      </div>
      <nav
        aria-label="Console"
        className={
          'flex flex-col gap-1 px-3 pb-4 max-[721px]:pt-3 ' +
          '[&_a]:rounded-lg [&_a]:px-3 [&_a]:py-2 [&_a]:text-base [&_a]:no-underline ' +
          '[&_[aria-current]]:bg-canvas [&_[aria-current]]:text-primary'
        }
      >
        <a href="#/" aria-current={current.view === 'overview' ? 'page' : undefined}>
          <Icon name="overview" />
          Overview
        </a>
        <a href="#/spend" aria-current={current.view === 'spend' ? 'page' : undefined}>
          <Icon name="spend" />
          Spend
        </a>
      </nav>
      <div
        className={'min-h-0 flex-1 overflow-auto px-3 pb-4 [scrollbar-gutter:stable] ' + 'max-[721px]:overflow-visible'}
      >
        <h2 className="flex justify-between px-3 py-2 font-sans! text-xs! font-semibold!">
          Running <span className="text-dim">{running.length}</span>
        </h2>
        {running.length ? (
          <SessionTree rows={running} parents={rows} now={now} opened={opened} selected={current.id} compact />
        ) : (
          <Empty>{loading ? 'Loading your sessions…' : 'Nothing is running right now.'}</Empty>
        )}
        <History omitted={omitted} rows={rows} now={now} opened={opened} selected={current.id} compact />
      </div>
      <div className="border-t px-6 py-4 max-[721px]:py-3">
        <Theme {...theme} />
        <Density {...density} />
        <small>{version ? `v${version}` : 'Version unknown'}</small>
      </div>
    </aside>
  );
}
export function OverviewPage({
  data,
  running,
  now,
  opened,
}: {
  data: Overview;
  running: SessionRow[];
  now: number;
  opened: string[];
}) {
  return (
    <div
      className={`${styles.page} grid grid-cols-1 gap-4 compact:gap-3 lg:grid-cols-[minmax(0,3fr)_minmax(280px,2fr)]`}
    >
      <header className="flex flex-wrap items-baseline gap-x-3 gap-y-1 lg:col-span-2">
        <h1 className="text-[24px]/8">Now</h1>
        <p className={`${styles.meta} tabular`}>
          {running.length ? (
            <>
              <Icon name="running" />
              {plural(running.length, 'worker')} working or starting
            </>
          ) : (
            'Nothing is running right now.'
          )}
        </p>
        <p className={`ml-auto ${styles.meta}`}>
          updated <TimeAgo at={data.now} now={now} />
        </p>
      </header>
      <section className="empty:hidden lg:col-span-2" aria-label="Current workers">
        {running.length ? (
          <SessionTree rows={running} parents={data.rows} now={now} opened={opened} />
        ) : (
          !data.rows.length && <p className="text-dim">No sessions yet. Ask your agent to delegate something.</p>
        )}
      </section>
      <Issues issues={data.issues} rows={data.rows} />
      <Metrics data={data} now={now} />
      <Swimlanes rows={data.rows} now={now} />
      <History omitted={data.history_omitted} rows={data.rows} now={now} opened={opened} />
    </div>
  );
}

function Page({
  current,
  state,
  now,
  running,
  opened,
}: {
  current: ReturnType<typeof route>;
  state: ReturnType<typeof useConsoleData>;
  now: number;
  running: SessionRow[];
  opened: string[];
}) {
  if (state.loading && !state.session)
    return (
      <div className={styles.center}>
        <h1>Loading your sessions…</h1>
      </div>
    );
  if (current.view === 'session' || current.view === 'watch') {
    if (state.invalid || state.unknown)
      return (
        <div className={styles.center}>
          <h1>{state.invalid ? 'Invalid session link' : 'Unknown session'}</h1>
          <p>
            It may have been removed. <a href="#/">Back to overview</a>
          </p>
        </div>
      );
    if (state.session?.session_id === current.id && state.session && state.overview)
      return current.view === 'watch' ? (
        <WatchView key={current.id} session={state.session} now={now} disconnected={state.disconnected} />
      ) : (
        <SessionView
          key={current.id}
          session={state.session}
          overview={state.overview}
          now={now}
          disconnected={state.disconnected}
          commandTarget={current.cmd}
        />
      );
    return (
      <div className={styles.center}>
        <h1>Session unavailable</h1>
        <p>Waiting for the server to reconnect.</p>
      </div>
    );
  }
  if (!state.overview)
    return (
      <div className={styles.center}>
        <h1>Waiting for delegate</h1>
        <p>The console will reconnect automatically.</p>
      </div>
    );
  return current.view === 'spend' ? (
    <Spend overview={state.overview} />
  ) : (
    <OverviewPage data={state.overview} running={running} now={now} opened={opened} />
  );
}
export default function App() {
  const [current, setRoute] = useState(route);
  const theme = useTheme();
  const density = useDensity();
  const state = useConsoleData(current.id);
  const now = useClock(state.overview?.now, state.disconnected);
  const wallNow = useClock();
  const { opened, mark } = useOpened();
  const [mobileOpen, setMobileOpen] = useState(false);
  const [version, setVersion] = useState<string>();
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  useEffect(() => {
    const controller = new AbortController();
    void api
      .ping(controller.signal)
      .then((ping) => {
        if (!controller.signal.aborted) setVersion(ping.version);
      })
      .catch(() => {
        /* version stays unknown until the server is reachable */
      });
    return () => controller.abort();
  }, [state.disconnected]);
  useEffect(() => {
    const onHash = () => {
      setRoute(route());
      setMobileOpen(false);
    };
    addEventListener('hashchange', onHash);
    return () => removeEventListener('hashchange', onHash);
  }, []);
  useEffect(() => {
    if (current.id && state.session?.session_id === current.id && !document.hidden && !opened.includes(current.id))
      mark(current.id);
  }, [state.session, current.id, opened, mark]);
  const running = state.overview?.rows.filter(live) ?? [];
  useTabState(running.length, current.view === 'watch' ? state.session : undefined, state.disconnected);
  const navigation = (
    <Sidebar
      current={current}
      running={running}
      rows={state.overview?.rows ?? []}
      now={now}
      opened={opened}
      loading={state.loading && !state.overview}
      theme={theme}
      density={density}
      version={version}
      omitted={state.overview?.history_omitted ?? 0}
    />
  );
  return (
    <>
      {/* biome-ignore lint/a11y/useValidAnchor: This anchor is the existing hash-navigation control. */}
      <a
        className="fixed -top-25 left-4 z-10 bg-card p-3 focus:top-2"
        href="#main"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById('main')?.focus();
        }}
      >
        Skip to content
      </a>
      <TimelineDefinitions />
      <div
        className={
          current.view === 'watch'
            ? 'grid h-dvh grid-cols-1'
            : 'grid h-dvh min-h-[400px] grid-cols-[216px_minmax(0,1fr)] lg:grid-cols-[248px_minmax(0,1fr)] ' +
              'max-[721px]:flex max-[721px]:flex-col'
        }
      >
        {current.view !== 'watch' && <div className="min-h-0 border-r bg-sidebar max-[721px]:hidden">{navigation}</div>}
        {current.view !== 'watch' && (
          <details
            className={
              'hidden max-h-[55dvh] flex-none overflow-auto border-b ' +
              'border-line bg-sidebar max-[721px]:block [&>summary]:px-5 [&>summary]:py-3 [&>summary]:text-base'
            }
            open={mobileOpen}
            onToggle={(e) => setMobileOpen(e.currentTarget.open)}
          >
            <summary>Sessions · {running.length} running</summary>
            {mobileOpen && navigation}
          </details>
        )}
        <main id="main" tabIndex={-1} className="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto">
          <div className="empty:hidden" role="status" aria-live="polite">
            {state.disconnected && (
              <p className="border-b bg-muted px-4 py-3 text-sm text-warning">
                Connection lost. Last response {duration(Math.max(0.001, wallNow - state.lastResponseAt / 1000))} ago.
                Showing the last known data. Retrying every 2 seconds while this tab is visible.
              </p>
            )}
          </div>
          <Page current={current} state={state} now={now} running={running} opened={opened} />
        </main>
      </div>
    </>
  );
}
