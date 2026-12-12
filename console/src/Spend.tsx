import { plural } from './polish';
import { useEffect, useState } from 'react';
import { api } from './api';
import { age } from './model';
import { Ledger } from './Ledger';
import { startPolling } from './polling';
import { calendarDays, groupSpend, percent, volume } from './spendModel';
import type { Grouping } from './spendModel';
import type { Overview, SpendData } from './types';
const colors = ['var(--accent)', 'var(--ok)', 'var(--warn)', 'var(--bad)', 'var(--dim)'];
const count = (value: number) => value.toLocaleString();
export function Spend({ overview }: { overview: Overview }) {
  const [days, setDays] = useState(7);
  const [by, setBy] = useState<Grouping>('model');
  const [data, setData] = useState<SpendData>();
  const [error, setError] = useState(false);
  const [coverage, setCoverage] = useState(false);
  useEffect(() => {
    setData(undefined);
    return startPolling(async signal => {
      try {
        const next = await api.spend(days, signal);
        if (!signal.aborted) { setData(next); setError(false); }
      } catch { if (!signal.aborted) setError(true); }
    });
  }, [days]);
  const groups = groupSpend(data?.rows ?? [], by);
  const dates = calendarDays(data?.now ?? overview.now, days);
  const daily = dates.map(day => groupSpend(data?.rows.filter(row => row.day === day) ?? [], by));
  const max = Math.max(1, ...daily.map(entries => entries.reduce((sum, entry) => sum + volume(entry), 0)));
  const total = data ? volume(data.totals) : 0;
  const quota = overview.quota?.codex;
  return <div className="page spend">
    <header className="page-header"><p className="eyebrow">Tokens from every attempt</p><h1>Spend</h1>
      <p className="muted">Reported usage, including failed attempts. Input includes its cached portion.</p></header>
    <div className="spend-top"><div>
      <div className="range" role="group" aria-label="Spend period">
        {[7, 30].map(value => <button key={value} aria-pressed={days === value} onClick={() => setDays(value)}>
          {value} days</button>)}
      </div>
      <label>Group by <select value={by} onChange={event => setBy(event.target.value as Grouping)}>
        <option value="model">Model</option><option value="role">Role</option><option value="owner_label">Owner</option>
      </select></label>
      <p>{data ? `${plural(data.totals.sessions, 'session')} · ${plural(total, 'reported token')}` : 'Loading spend…'}</p>
    </div><section className="limit-block" aria-label="Codex quota"><h2>Codex quota</h2>
      <p className="meta">observed limit use, not cost</p>
      {quota?.windows.length ? <>{quota.windows.map(window => <label className="limit" key={window.label}>
        {window.label} · {window.used}% used
        <progress aria-label={`Codex ${window.label} used`} max="100" value={window.used}/>
      </label>)}<small>reported {age(quota.at, overview.now)}</small></> : <p>no limit data</p>}
    </section></div>
    <div role="status">{error && <p className="notice warn">Spend disconnected. Showing last known data; retrying.</p>}</div>
    <section aria-label="Daily token chart"><h2>Tokens by day</h2>
      <p className="meta">Solid: uncached input + output. Lighter: cached input. Scale starts at zero.</p>
      <ul className="spend-legend">{groups.map((group, i) => <li key={group.label}>
        <span style={{ background: colors[i % colors.length] }} aria-hidden="true"/>{group.label}</li>)}</ul>
      <div className="spend-chart">{dates.map((day, index) => <div className="spend-day" key={day}>
        <span className="meta">{day}</span><div className="spend-track" role="img"
          aria-label={`${day}: ${daily[index].map(g =>
            `${g.label}, ${g.in} in, ${g.cached} cached, ${g.out} out`).join('; ') || '0 tokens'}`}>
          {groups.map((group, i) => {
            const entry = daily[index].find(g => g.label === group.label);
            if (!entry) return null;
            const cached = Math.min(entry.in, entry.cached);
            return <span className="spend-segment" key={group.label} style={{
              width: `${volume(entry) / max * 100}%`, background: colors[i % colors.length],
            }}><span className="spend-cached" style={{ width: `${percent(cached, volume(entry))}%` }}/></span>;
          })}
        </div><span className="meta">{count(daily[index].reduce((sum, g) => sum + volume(g), 0))}</span>
      </div>)}</div>
    </section>
    <div className="spend-table"><table><caption>Reported tokens by {by === 'owner_label' ? 'owner' : by}</caption>
      <thead><tr>{['Group', 'Sessions', 'In (% cached)', 'Out', 'Share of total'].map(label =>
        <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{groups.map(group => <tr key={group.label}><th scope="row">{group.label}</th>
        <td>{count(group.sessions)}</td><td>{count(group.in)} ({percent(group.cached, group.in).toFixed(1)}% cached)</td>
        <td>{count(group.out)}</td><td>{percent(volume(group), total).toFixed(1)}%</td></tr>)}</tbody>
    </table></div>
    {data && !groups.length && <p>No sessions in this period.</p>}
    <p className="meta">Share includes all reported input + output tokens. Missing usage contributes no tokens.
      Sessions spanning models count in each model group; regrouped counts sum these memberships.
      Days use the server’s local calendar and session creation date.</p>
    <details onToggle={event => setCoverage(event.currentTarget.open)}><summary>Command minutes coverage · last 7 days</summary>
      {coverage && <Ledger data={overview}/>}</details>
  </div>;
}
