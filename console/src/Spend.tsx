import { plural } from './polish';
import { Icon } from './icons';
import { useEffect, useState } from 'react';
import { api } from './api';
import { QuotaLimits } from './components';
import { Ledger } from './Ledger';
import { startPolling } from './polling';
import { add, calendarDays, groupSpend, percent, volume } from './spendModel';
import type { Grouping } from './spendModel';
import type { Overview, SpendData } from './types';
const colors = ['var(--accent)', 'var(--ok)', 'var(--warn)', 'var(--bad)', 'var(--dim)'];
const count = (value: number | null) => value === null ? 'unknown' : value.toLocaleString();
const share = (part: number | null, total: number | null) => {
  const value = percent(part, total);
  return value === null ? 'unknown' : `${value.toFixed(1)}%`;
};
const dailyVolume = (entries: ReturnType<typeof groupSpend>) => entries.reduce<number | null>((sum, g) => add(sum, volume(g)), 0);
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
  const max = Math.max(1, ...daily.map(entries => dailyVolume(entries) ?? 0));
  const total = data ? volume(data.totals) : 0;
  const tokens = total === null ? 'unknown tokens' : plural(total, 'reported token');
  return <div className="page spend">
    <header className="page-header"><p className="eyebrow">Tokens from every attempt</p><h1><Icon name="spend"/>Spend</h1>
      <p className="muted">Reported usage, including failed attempts. Input includes its cached portion.</p></header>
    <div className="spend-top"><div>
      <div className="range" role="group" aria-label="Spend period">
        {[7, 30].map(value => <button key={value} aria-pressed={days === value} onClick={() => setDays(value)}>
          {value} days</button>)}
      </div>
      <label>Group by <select value={by} onChange={event => setBy(event.target.value as Grouping)}>
        <option value="model">Model</option><option value="role">Role</option><option value="owner_label">Owner</option>
      </select></label>
      <p>
        {data ? `${plural(data.totals.sessions, 'session')} · ${tokens}` : 'Loading spend…'}
        {data?.totals.usage_incomplete === true ? ' · incomplete (lower bounds)' : ''}
      </p>
    </div><QuotaLimits quota={overview.quota} now={overview.now} heading="Codex quota"/></div>
    <div role="status">{error && <p className="notice warn">Spend disconnected. Showing last known data; retrying.</p>}</div>
    <section aria-label="Daily token chart"><h2>Tokens by day</h2>
      <p className="meta">Solid: uncached input + output. Lighter: cached input. Scale starts at zero.</p>
      <ul className="spend-legend">{groups.map((group, i) => <li key={group.label}>
        <span style={{ background: colors[i % colors.length] }} aria-hidden="true"/>{group.label}</li>)}</ul>
      <div className="spend-chart">{dates.map((day, index) => <div className="spend-day" key={day}>
        <span className="meta">{day}</span><div className="spend-track" role="img"
          aria-label={`${day}: ${daily[index].map(g =>
            `${g.label}, ${count(g.in)} in, ${count(g.cached)} cached, ${count(g.out)} out`).join('; ') || '0 tokens'}`}>
          {groups.map((group, i) => {
            const entry = daily[index].find(g => g.label === group.label);
            if (!entry) return null;
            const size = volume(entry);
            if (size === null) return null;
            const cached = entry.in === null || entry.cached === null ? null : Math.min(entry.in, entry.cached);
            return <span className="spend-segment" key={group.label} style={{
              width: `${size / max * 100}%`, background: colors[i % colors.length],
            }}><span className="spend-cached" style={{ width: `${percent(cached, size) ?? 0}%` }}/></span>;
          })}
        </div><span className="meta">{count(dailyVolume(daily[index]))}</span>
      </div>)}</div>
    </section>
    <div className="spend-table"><table><caption>Reported tokens by {by === 'owner_label' ? 'owner' : by}</caption>
      <thead><tr>{['Group', 'Sessions', 'In (% cached)', 'Out', 'Share of total'].map(label =>
        <th key={label} scope="col">{label}</th>)}</tr></thead>
      <tbody>{groups.map(group => <tr key={group.label}><th scope="row">{by === 'model' && <Icon name="model"/>}{group.label}</th>
        <td>{count(group.sessions)}</td><td>{count(group.in)} ({share(group.cached, group.in)} cached)</td>
        <td>{count(group.out)}{group.usage_incomplete === true ? ' · incomplete (lower bound)' : ''}</td>
        <td>{share(volume(group), total)}</td></tr>)}</tbody>
    </table></div>
    {data && !groups.length && <p>No sessions in this period.</p>}
    <p className="meta">Share includes all reported input + output tokens. Missing usage makes affected totals and shares unknown.
      Sessions spanning models count in each model group; regrouped counts sum these memberships.
      Days use the server’s local calendar and session creation date.</p>
    <details onToggle={event => setCoverage(event.currentTarget.open)}><summary>Command minutes coverage · last 7 days</summary>
      {coverage && <Ledger data={overview}/>}</details>
  </div>;
}
