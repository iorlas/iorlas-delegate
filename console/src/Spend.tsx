import { Table } from './ui/Table';
import { Range } from './ui/Range';
import { styles } from './styles';
import { percentage, share, speedLabel, groupLabel, calendarDate, exact, exactTime, plural, tokenText } from './humanize';
import { Disclosure } from './ui/Disclosure';
import { Num } from './ui/Num';
import { useEffect, useState } from 'react';
import { api } from './api';
import { QuotaLimits } from './Quota';
import { Ledger } from './Ledger';
import { startPolling, useClock } from './polling';
import { aggregateVolume, concentration, groupSpend, laneSpend, lowerBound, percent, volume } from './spendModel';
import type { Grouping } from './spendModel';
import type { Overview, SpendData } from './types';
import { Meter } from './ui/Meter';
function Lanes({ data }: { data?: SpendData }) {
  return <section aria-label="Lanes" className="grid min-w-0 gap-3"><h2>Lanes</h2>
    <p className={styles.meta}>Spend uses each lane's budget period. Sessions and transitions use the selected window.</p>
    {data?.lanes_error && <p className="text-warning">{data.lanes_error}</p>}
    {!data ? <p>Loading lanes…</p> : !data.lanes_error && !data.lanes?.length && <p>No lanes in this period.</p>}
    {data?.lanes?.map(laneSpend).map(lane => <article key={lane.name} className="min-w-0 border-b py-2">
      <div className="flex flex-wrap items-center gap-2"><h3 className="wrap-anywhere">{lane.name}</h3>
        <span className="rounded border px-2 text-xs">{lane.kind}</span></div>
      <p className="tabular">{lane.spent}{lane.ceiling} · {plural(lane.sessions, 'session')}</p>
      {lane.used !== null && <Meter label={`${lane.name} budget used`} value={lane.used}/>}
      <p className={styles.meta}>Reserve: ${lane.reserve_usd.toFixed(2)}</p>
      {lane.unknown_costs > 0 && <p className="text-warning">
        {plural(lane.unknown_costs, 'unknown cost')} · Lane blocked; reconcile costs.</p>}
      {lane.exhausted_until !== null && <p className="text-warning">Exhausted until {exactTime(lane.exhausted_until)}</p>}
      {!!lane.transitions.length && <ul className="text-xs">{lane.transitions.map(t =>
        <li key={`${t.route}:${t.reason}`}>{t.route || 'Unknown route'} · {t.reason} × {t.count}</li>)}</ul>}
    </article>)}
  </section>;
}
const observed = (entry: Parameters<typeof lowerBound>[0]) =>
  `${lowerBound(entry) && volume(entry) !== null ? '≥ ' : ''}${exact(volume(entry))}`;
const fields = (g: Parameters<typeof observed>[0]) => tokenText(g, exact);
const columns = ['Group', 'Tokens', 'Share of known usage', 'Sessions', 'In / out', 'Speed'] as const;
export function Spend({ overview }: { overview: Overview }) {
  const now = useClock(overview.now);
  const [days, setDays] = useState(7);
  const [by, setBy] = useState<Grouping>('model');
  const [data, setData] = useState<SpendData>();
  const [error, setError] = useState(false);
  const [coverage, setCoverage] = useState(false);
  const [sort, setSort] = useState<string>('Tokens');
  const [ascending, setAscending] = useState(false);
  useEffect(() => startPolling(async signal => {
    try {
      const next = await api.spend(days, signal);
      if (!signal.aborted) { setData(next); setError(false); }
    } catch { if (!signal.aborted) setError(true); }
  }), [days]);
  const groups = groupSpend(data?.rows ?? [], by), dates = data?.calendar_days ?? [];
  const speed = (label: string) => {
    const sample = by === 'model'
      ? data?.speed.find(sample => `${sample.harness} / ${sample.model}` === label) : undefined;
    return sample && sample.turns > 0 && Number.isFinite(sample.tokens_per_s) && sample.tokens_per_s! >= 0
      ? sample.tokens_per_s : null;
  };
  const sorted = [...groups].sort((a, b) => {
    const value = (g: typeof a) => sort === 'Group' ? groupLabel(g.label, by) : sort === 'Sessions' ? g.sessions
      : sort === 'Speed' ? speed(g.label) : sort === 'In / out' ? g.in : volume(g);
    const av = value(a), bv = value(b);
    if (av === null || bv === null) return av === bv ? a.label.localeCompare(b.label) : av === null ? 1 : -1;
    const diff = typeof av === 'string' ? av.localeCompare(String(bv)) : av - Number(bv);
    return (ascending ? diff : -diff) || a.label.localeCompare(b.label);
  });
  const sortBy = (next: string) => { setAscending(sort === next ? !ascending : next === 'Group'); setSort(next); };
  const daily = dates.map(day => groupSpend(data?.rows.filter(row => row.day === day) ?? [], by));
  const zeroDay = (index: number) => daily[index]!.every(group => volume(group) === 0 && group.usage_incomplete === false);
  const dayRuns: { first: number; last: number }[] = [];
  dates.forEach((_, index) => {
    const previous = dayRuns.at(-1);
    if (data?.days === 30 && previous && zeroDay(index) && zeroDay(previous.first)) previous.last = index;
    else dayRuns.push({ first: index, last: index });
  });
  const max = Math.max(1, ...daily.map(entries => aggregateVolume(entries) ?? 0));
  const total = data ? volume(data.totals) : null, top = data ? concentration(data) : null;
  return <div className={`${styles.page} grid min-w-0 gap-6`}>
    <header className="flex flex-wrap items-center justify-between gap-2">
      <h1>Spend</h1><div className="flex flex-wrap items-center gap-2">
        <Range label="Spend period" value={days} onChange={setDays} options={[[7, '7 days'], [30, '30 days']]}/>
        <label><span className="sr-only">Group by</span><select value={by}
          onChange={event => { setBy(event.target.value as Grouping); setSort('Tokens'); }}>
          <option value="model">Model</option><option value="role">Role</option><option value="owner_label">Conversation</option>
        </select></label>
      </div>
    </header>
    <div><p className="text-[32px] leading-10 font-semibold tabular">{data ? `${observed(data.totals)} tokens` : 'Loading spend…'}</p>
      {data && <p>{plural(data.totals.sessions, 'session')} · {plural(data.totals.unknown_sessions, 'session')} with unknown usage</p>}
      {data && <p className={styles.meta} title={top == null ? undefined : `${top}% of known usage`}>
        Top 3 sessions = {top === null ? 'unknown' : percentage(top)} of known usage.</p>}
      <div role="status">{(error || data && data.days !== days) && <p className="text-warning text-sm">
        Spend {error ? 'disconnected.' : 'updating.'} {data
          ? `Showing last known ${data.days}-day data${error ? '; retrying.' : '.'}` : 'Retrying.'}</p>}</div>
      {data && total === null && <p>Token usage is unknown.</p>}
      {data && total === 0 && <p>No measured usage.{lowerBound(data.totals) && ' Some usage is unknown.'}</p>}
    </div>
    <div className="grid min-w-0 gap-6 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
      <section aria-label="Daily token chart" className="min-w-0"><h2 className="mb-2">Tokens by day</h2>
        <p className={styles.meta}>Solid: uncached input + output. Pattern: cache. Hatch: incomplete. Zero-based.</p>
        <div className="mt-3">{dayRuns.map(({ first: index, last }) => last > index ? <p key={dates[index]!}
          className={`border-b py-2 ${styles.meta}`} title={dates.slice(index, last + 1).join(', ')}>
          {calendarDate(dates[index]!)}–{calendarDate(dates[last]!)}: no usage</p> : <details key={dates[index]!}>
          <summary className="grid grid-cols-[64px_minmax(0,1fr)_72px] items-center gap-2 py-2 tabular text-xs">
            <span title={dates[index]!}>{calendarDate(dates[index]!)} ▸</span>
            <span className={`flex h-4 bg-muted ${daily[index]!.some(lowerBound) ? 'token-partial' : ''}`} role="img"
              aria-label={`${dates[index]!}: ${daily[index]!.map(g =>
                `${g.label}, ${observed(g)} tokens; ${fields(g)}`).join('; ') || '0 tokens'}`}>
              {(() => {
                const size = aggregateVolume(daily[index]!);
                const cached = daily[index]!.reduce((sum, g) => sum + Math.min(g.in ?? 0, g.cached ?? 0), 0);
                return !size ? null : <span
                  className={`flex h-full justify-end bg-primary ${daily[index]!.some(lowerBound) ? 'token-partial' : ''}`}
                  style={{ width: `max(3px, ${size / max * 100}%)` }}>
                  <span className="h-full token-cache" style={{ width: `${percent(cached, size)}%` }}/></span>;
              })()}
            </span><span className="text-right">
              {daily[index]!.some(lowerBound) && aggregateVolume(daily[index]!) !== null ? '≥ ' : ''}
              {exact(aggregateVolume(daily[index]!))}</span>
          </summary><ul className="pb-2 pl-4 text-xs">{daily[index]!.map(g => <li key={g.label}>
            {groupLabel(g.label, by)}: {observed(g)} tokens · {fields(g)}
          </li>)}{!daily[index]!.length && <li>No usage.</li>}</ul>
        </details>)}</div>
      </section><QuotaLimits quota={overview.quota} now={now}/>
    </div>
    <Lanes data={data}/>
    {!!groups.length && <section aria-label="Usage comparison" className="usage">
      <h2>Tokens by {by === 'owner_label' ? 'conversation' : by}</h2>
      <label className="sort-usage">Sort usage <select value={`${sort}:${ascending}`} onChange={event => {
        const [key, asc] = event.target.value.split(':'); setSort(key!); setAscending(asc === 'true');
      }}>{columns.filter(key => by === 'model' || key !== 'Speed').flatMap(key => [false, true].map(asc =>
        <option key={`${key}:${asc}`} value={`${key}:${asc}`}>{key} · {asc ? 'ascending' : 'descending'}</option>))}</select></label>
      <Table label="Reported usage"><thead><tr>{columns.map(key =>
        <th key={key} scope="col" className={key === 'Speed' && by !== 'model' ? 'hidden' : ''}
          aria-sort={sort === key ? ascending ? 'ascending' : 'descending' : 'none'}>
          <button type="button" onClick={() => sortBy(key)} aria-label={key === 'Speed' ? 'Speed (out tokens/s)' : undefined}>
            {key}{sort === key ? ascending ? ' ↑' : ' ↓' : ''}</button></th>)}</tr></thead>
        <tbody>{sorted.map(g => <tr key={g.label}>
          <th scope="row" title={g.label} aria-label={groupLabel(g.label, by)}><span className="group-name">{groupLabel(g.label, by)}</span>
            <details className="more"><summary>{groupLabel(g.label, by)}</summary><div className="font-normal py-2">
              {observed(g)} tokens · {plural(g.sessions, 'session')}<br/>
              {fields(g)}<br/>
              <span title={`${percent(volume(g), total) ?? 'unknown'}%`}>Share: {share(volume(g), total)}</span><br/>
              {by === 'model' && `Speed: ${speedLabel(speed(g.label))} · 7 days`}
            </div></details></th>
          <td title={observed(g)}>{lowerBound(g) && volume(g) !== null ? '≥ ' : ''}<Num value={volume(g)}/></td>
          <td title={`${percent(volume(g), total) ?? 'unknown'}%`}>{share(volume(g), total)}</td>
          <td>{exact(g.sessions)}</td><td title={g.usage_incomplete == null ? 'Completeness unknown' : fields(g)}>{tokenText(g)}</td>
          <td className={by !== 'model' ? 'hidden' : ''} title={`${speed(g.label) ?? 'unknown'} tokens/s`}>
            {speedLabel(speed(g.label))}</td></tr>)}</tbody>
      </Table>
    </section>}
    {data && !groups.length && <p>No sessions in this period.</p>}
    <Disclosure title="Command minutes coverage · last 7 days" onToggle={event => setCoverage(event.currentTarget.open)}>
      {coverage && <Ledger data={overview}/>}</Disclosure>
  </div>;
}
