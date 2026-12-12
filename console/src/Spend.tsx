import { useEffect, useState } from 'react';
import { api } from './api';
import { QuotaLimits } from './components';
import { calendarDate, exact, groupLabel, percentage, plural, share, speedLabel } from './humanize';
import { Icon } from './icons';
import { Ledger } from './Ledger';
import { startPolling } from './polling';
import type { Grouping } from './spendModel';
import { aggregateVolume, categoryColor, concentration, groupSpend, lowerBound, percent, volume } from './spendModel';
import type { Overview, SpendData } from './types';
import { Disclosure } from './ui/Disclosure';
import { Empty } from './ui/Empty';
import { Num } from './ui/Num';

const observed = (entry: Parameters<typeof lowerBound>[0]) =>
  `${lowerBound(entry) && volume(entry) !== null ? '≥ ' : ''}${exact(volume(entry))}`;
export function Spend({ overview }: { overview: Overview }) {
  const [days, setDays] = useState(7);
  const [by, setBy] = useState<Grouping>('model');
  const [data, setData] = useState<SpendData>();
  const [error, setError] = useState(false);
  const [coverage, setCoverage] = useState(false);
  const [sort, setSort] = useState<'tokens' | 'sessions' | 'speed'>('tokens');
  const [ascending, setAscending] = useState(false);
  useEffect(() => {
    setData(undefined);
    return startPolling(async (signal) => {
      try {
        const next = await api.spend(days, signal);
        if (!signal.aborted) {
          setData(next);
          setError(false);
        }
      } catch {
        if (!signal.aborted) setError(true);
      }
    });
  }, [days]);
  const groups = groupSpend(data?.rows ?? [], by);
  const dates = data?.calendar_days ?? [];
  const speed = (label: string) => {
    const sample =
      by === 'model' ? overview.speed.find((sample) => `${sample.harness} / ${sample.model}` === label) : undefined;
    return sample &&
      sample.turns > 0 &&
      Number.isFinite(sample.tokens_per_s) &&
      sample.tokens_per_s != null &&
      sample.tokens_per_s >= 0
      ? sample.tokens_per_s
      : null;
  };
  const sorted = [...groups].sort((a, b) => {
    const value = (group: typeof a) =>
      sort === 'tokens' ? volume(group) : sort === 'sessions' ? group.sessions : speed(group.label);
    const av = value(a),
      bv = value(b);
    if (av === null || bv === null) return av === bv ? a.label.localeCompare(b.label) : av === null ? 1 : -1;
    return (ascending ? av - bv : bv - av) || a.label.localeCompare(b.label);
  });
  const top = data ? concentration(data) : null;
  const sortBy = (next: typeof sort) => {
    setAscending(sort === next ? !ascending : false);
    setSort(next);
  };
  const daily = dates.map((day) => groupSpend(data?.rows.filter((row) => row.day === day) ?? [], by));
  const max = Math.max(1, ...daily.map((entries) => entries.reduce((sum, group) => sum + (volume(group) ?? 0), 0)));
  const total = data ? volume(data.totals) : 0;
  const tokens = data ? `${observed(data.totals)} tokens` : '';
  return (
    <div className="page spend">
      <header className="page-header">
        <p className="eyebrow">Tokens from every attempt</p>
        <h1>
          <Icon name="spend" />
          Spend
        </h1>
        <p className="muted">Reported usage, including failed attempts. Input includes its cached portion.</p>
      </header>
      <div className="spend-top">
        <div>
          <fieldset className="range" aria-label="Spend period">
            {[7, 30].map((value) => (
              <button type="button" key={value} aria-pressed={days === value} onClick={() => setDays(value)}>
                {value} days
              </button>
            ))}
          </fieldset>
          <label>
            Group by{' '}
            <select value={by} onChange={(event) => setBy(event.target.value as Grouping)}>
              <option value="model">Model</option>
              <option value="role">Role</option>
              <option value="owner_label">Owner</option>
            </select>
          </label>
          <p>
            {data ? `${plural(data.totals.sessions, 'session')} · ${tokens}` : 'Loading spend…'}
            {data &&
              data.totals.unknown_sessions > 0 &&
              ` · ${plural(data.totals.unknown_sessions, 'session')} with unknown usage`}
            {data && lowerBound(data.totals) && ' · lower bound'}
          </p>
        </div>
        <QuotaLimits quota={overview.quota} now={overview.now} heading="Codex quota" />
      </div>
      <div role="status">
        {error && <p className="notice warn">Spend disconnected. Showing last known data; retrying.</p>}
      </div>
      <p className="concentration" title={top == null ? undefined : `${top}% of known usage`}>
        Top 3 sessions = {top === null ? 'unknown' : percentage(top)} of known usage.
        {top === null && ' No token usage has been observed.'}
      </p>
      <section aria-label="Daily token chart">
        <h2>Tokens by day</h2>
        <p className="meta">
          Solid: uncached input + output. Lighter: cached input. Scale starts at zero. Unknown volumes have no bar.
        </p>
        <ul className="spend-legend">
          {groups.map((group) => (
            <li key={group.label} title={group.label}>
              <span style={{ background: categoryColor(group.label) }} aria-hidden="true" />
              {groupLabel(group.label, by)}
            </li>
          ))}
        </ul>
        <div className="spend-chart">
          {dates.map((day, index) => (
            <div className="spend-day" key={day}>
              <span className="meta" title={day}>
                {calendarDate(day)}
              </span>
              <div
                className={`spend-track ${(daily[index] ?? []).some(lowerBound) ? 'partial-day' : ''}`}
                role="img"
                aria-label={`${day}: ${
                  (daily[index] ?? [])
                    .map(
                      (g) =>
                        `${g.label}, ${observed(g)} tokens, ${exact(g.in)} in, ` +
                        `${exact(g.cached)} cached, ${exact(g.out)} out`,
                    )
                    .join('; ') || '0 tokens'
                }`}
              >
                {groups.map((group) => {
                  const entry = (daily[index] ?? []).find((g) => g.label === group.label);
                  if (!entry) return null;
                  const size = volume(entry);
                  if (size === null) return null;
                  const cached = entry.in === null || entry.cached === null ? null : Math.min(entry.in, entry.cached);
                  return (
                    <span
                      className={`spend-segment ${lowerBound(entry) ? 'incomplete-segment' : ''}`}
                      title={lowerBound(entry) ? `${groupLabel(group.label, by)}: lower bound` : group.label}
                      key={group.label}
                      style={{
                        width: `${(size / max) * 100}%`,
                        background: categoryColor(group.label),
                      }}
                    >
                      <span className="spend-cached" style={{ width: `${percent(cached, size) ?? 0}%` }} />
                    </span>
                  );
                })}
              </div>
              <span className="meta">
                {(daily[index] ?? []).some(lowerBound) && aggregateVolume(daily[index] ?? []) !== null ? '≥ ' : ''}
                {exact(aggregateVolume(daily[index] ?? []))}
              </span>
            </div>
          ))}
        </div>
      </section>
      <section className="spend-table" aria-label="Usage comparison">
        <table>
          <caption>Reported tokens by {by === 'owner_label' ? 'owner' : by}</caption>
          <thead>
            <tr>
              <th scope="col">Group</th>
              {(['sessions', 'tokens', 'speed'] as const).map((key) => (
                <th key={key} scope="col" aria-sort={sort === key ? (ascending ? 'ascending' : 'descending') : 'none'}>
                  <button type="button" onClick={() => sortBy(key)}>
                    {key === 'speed' ? 'Speed (out tokens/s)' : key === 'tokens' ? 'Tokens' : 'Sessions'}
                    <span className="sort-arrow" aria-hidden="true">
                      {sort === key ? (ascending ? ' ↑' : ' ↓') : ' ↕'}
                    </span>
                  </button>
                </th>
              ))}
              <th scope="col">In (% cached)</th>
              <th scope="col">Out</th>
              <th scope="col">Share of known usage</th>
            </tr>
          </thead>
          <tbody>
            {sorted.map((group) => (
              <tr
                key={group.label}
                className={group.usage_incomplete !== false || volume(group) === null ? 'usage-uncertain' : undefined}
              >
                <th scope="row" title={group.label}>
                  {by === 'model' && <Icon name="model" />}
                  {groupLabel(group.label, by)}
                </th>
                <td>
                  <Num value={group.sessions} compact={false} />
                </td>
                <td title={observed(group)}>
                  {lowerBound(group) && volume(group) !== null ? '≥ ' : ''}
                  <Num value={volume(group)} />
                </td>
                <td title={`${speed(group.label) ?? 'unknown'} tokens/s`}>{speedLabel(speed(group.label))}</td>
                <td title={`Input: ${exact(group.in)}; cached: ${exact(group.cached)}`}>
                  <Num value={group.in} /> ({share(group.cached, group.in)} cached)
                </td>
                <td>
                  <Num value={group.out} />
                  {group.usage_incomplete === true
                    ? ' · incomplete (lower bound)'
                    : group.usage_incomplete == null
                      ? ' · completeness unknown'
                      : ''}
                </td>
                <td title={`${percent(volume(group), total) ?? 'unknown'}%`}>{share(volume(group), total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </section>
      {data && !groups.length && <Empty>No sessions in this period.</Empty>}
      <p className="meta">
        Shares and top sessions use known input + output tokens, including partial observations. Missing usage is
        excluded from the denominator. Lower bounds use ≥; entirely unknown groups have no numeric bar. Hatched days
        contain missing or incomplete usage. Cache percentages use known counts and may be partial. Sessions spanning
        models count in each model group; regrouped counts sum these memberships. Days use the server’s local calendar
        and session creation date. Speed is the model’s rolling 7-day median output tokens/s, including tool and idle
        time; owner and role speed is unknown. Incomplete token counts are lower bounds; their ratios are provisional.
      </p>
      <Disclosure
        title="Command minutes coverage · last 7 days"
        onToggle={(event) => setCoverage(event.currentTarget.open)}
      >
        {coverage && <Ledger data={overview} />}
      </Disclosure>
    </div>
  );
}
