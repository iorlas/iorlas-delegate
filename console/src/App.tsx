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
      const [id = '', query] = hash.slice(view === 'watch' ? 8 : 10).split('?');
      return { view, id: decodeURIComponent(id), cmd: new URLSearchParams(query).get('cmd') ?? undefined };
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
    <label className="theme-label">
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
    <label className="theme-label">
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
    <aside>
      <div className="brand">
        <span aria-hidden="true">✻</span> Delegate
      </div>
      <p className="sidebar-caption">A quiet view of delegated work.</p>
      <nav aria-label="Console">
        <a href="#/" aria-current={current.view === 'overview' ? 'page' : undefined}>
          <Icon name="overview" />
          Overview
        </a>
        <a href="#/spend" aria-current={current.view === 'spend' ? 'page' : undefined}>
          <Icon name="spend" />
          Spend
        </a>
      </nav>
      <div className="session-nav">
        <h2 className="section-heading">
          Running <span className="muted">{running.length}</span>
        </h2>
        {running.length ? (
          <SessionTree rows={running} now={now} opened={opened} selected={current.id} compact />
        ) : (
          <Empty>{loading ? 'Loading your sessions…' : 'Nothing is running right now.'}</Empty>
        )}
        <History omitted={omitted} rows={rows} now={now} opened={opened} selected={current.id} compact />
      </div>
      <div className="sidebar-footer">
        <Theme {...theme} />
        <Density {...density} />
        <small>Delegate console · {version ?? 'version unknown'}</small>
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
    <div className="page overview">
      <header className="page-header">
        <h1>Now</h1>
        <p className="muted">
          {running.length ? `${plural(running.length, 'worker')} working or starting` : 'Nothing is running right now.'}
          {' · '}updated <TimeAgo at={data.now} now={now} />
        </p>
      </header>
      <section className="workers" aria-label="Current workers">
        {running.length ? (
          <SessionTree rows={running} now={now} opened={opened} />
        ) : (
          !data.rows.length && <p className="muted">No sessions yet. Ask your agent to delegate something.</p>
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
      <div className="center-state">
        <h1>Loading your sessions…</h1>
      </div>
    );
  if (current.view === 'session' || current.view === 'watch') {
    if (state.invalid || state.unknown)
      return (
        <div className="center-state">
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
      <div className="center-state">
        <h1>Session unavailable</h1>
        <p>Waiting for the server to reconnect.</p>
      </div>
    );
  }
  if (!state.overview)
    return (
      <div className="center-state">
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
  }, []);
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
      <button
        type="button"
        className="skip"
        onClick={(e) => {
          e.preventDefault();
          document.getElementById('main')?.focus();
        }}
      >
        Skip to content
      </button>
      <TimelineDefinitions />
      <div className={`workspace ${current.view === 'watch' ? 'watch-workspace' : ''}`}>
        {current.view !== 'watch' && <div className="desktop-sidebar">{navigation}</div>}
        {current.view !== 'watch' && (
          <details className="mobile-sidebar" open={mobileOpen} onToggle={(e) => setMobileOpen(e.currentTarget.open)}>
            <summary>Sessions · {running.length} running</summary>
            {mobileOpen && navigation}
          </details>
        )}
        <main id="main" tabIndex={-1}>
          <div className="connection" role="status" aria-live="polite">
            {state.disconnected && (
              <p>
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
