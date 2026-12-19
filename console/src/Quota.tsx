import { useEffect, useRef, useState } from 'react';
import { api } from './api';
import { age, duration, percentage, share, tokenText } from './humanize';
import { groupSpend, lowerBound, volume } from './spendModel';
import { pace } from './pace';
import { Meter } from './ui/Meter';
import type { Overview, SpendData } from './types';
const windowLabel = (m: number) => m >= 10080 ? 'weekly' : m % 60 ? `${m} min` : `${m / 60} h`;
function windows(quota: Overview['quota'], now: number) {
  return Object.entries(quota ?? {}).flatMap(([name, r]) => r.windows.map(w => ({
    name, label: windowLabel(w.window_minutes), nameLabel: name.charAt(0).toUpperCase() + name.slice(1), w, at: r.at,
    p: pace(w.used, w.window_minutes, w.resets_at, r.at, now) }))); }
export function QuotaLimits({ quota, now }: { quota: Overview['quota']; now: number }) {
  const entries = windows(quota, now); return <section className="text-xs" aria-label="Quota"><h2>Quota</h2>
    <p>Projects usage at reset from average pace.</p>
    {entries.length ? entries.map(({ name, nameLabel, label, w, at, p }) =>
      <div key={name + w.name} className={p.warning ? 'text-warning' : 'text-dim'}>
      <p>{nameLabel} · {label} · {p.left === null ? 'remaining unknown' : `${percentage(p.left)} remaining`}
        {' · '}{p.text}</p><p>{percentage(p.left === null ? null : w.used)} used · {percentage(p.projected)} projected · {
          w.resets_at != null && Number.isFinite(w.resets_at) ? w.resets_at > now
            ? `resets in ${duration(w.resets_at - now)}` : 'Reset time passed; awaiting observation' : 'Reset time unknown'}
        {' · observed '}{Number.isFinite(at) && at <= now ? age(at, now) : 'unknown'}</p>
      {p.left !== null && <Meter label={`${name} ${label} used`} value={w.used}/>}</div>) : <p>Limit data is unavailable.</p>}
  </section>; }
export function QuotaBar({ data, now }: { data?: Overview; now: number }) {
  const [open, setOpen] = useState(false), [spend, setSpend] = useState<SpendData | null>();
  const button = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!open) return; const controller = new AbortController();
    setSpend(undefined); void api.spend(7, controller.signal).then(d => { if (!controller.signal.aborted) setSpend(d); })
      .catch(() => { if (!controller.signal.aborted) setSpend(null); });
    const close = (e: KeyboardEvent) => { if (e.key === 'Escape') { setOpen(false); button.current?.focus(); } };
    document.addEventListener('keydown', close);
    return () => { controller.abort(); document.removeEventListener('keydown', close); };
  }, [open]);
  const entries = windows(data?.quota ?? null, now).sort((a, b) =>
    (a.p.warning ? a.p.hours ?? Infinity : Infinity) - (b.p.warning ? b.p.hours ?? Infinity : Infinity));
  // biome-ignore lint/a11y/noStaticElementInteractions: Contains the popover trigger and focusable content.
  return <div className="quota-bar relative" onBlur={e => {
    if (!e.currentTarget.contains(e.relatedTarget)) setOpen(false);
  }} onMouseLeave={e => { if (!e.currentTarget.contains(document.activeElement)) setOpen(false); }}>
    <button ref={button} type="button" aria-label="Quota" aria-expanded={open} aria-controls="quota-details"
    className="flex gap-3 text-xs" onMouseEnter={() => setOpen(true)} onClick={() => setOpen(true)}>
    {entries.length ? entries.map(({ name, nameLabel, label, w, p }) => <span key={name + w.name}
      className={`quota-mini ${p.warning ? 'text-warning' : p.state === 'healthy' ? 'text-success' : 'text-dim'}`}>
      {nameLabel} · {label} · {p.left === null ? '—' : `${percentage(p.left)} left`} · {p.text}
      <Meter label={`${name} ${label} remaining`} value={p.left ?? undefined} remaining/></span>) : 'Quota unavailable'}</button>
    {open && <div id="quota-details" className="absolute right-0 z-20 w-[240px] max-h-96 overflow-auto border bg-muted p-4 shadow-lg">
      <QuotaLimits quota={data?.quota ?? null} now={now}/><p className="mt-3">Delegate tokens · last 7 days</p>
      {spend === null ? <p>Spend unavailable</p> : spend ? groupSpend(spend.rows, 'harness').map(g =>
        <p key={g.label}>{g.label} · {lowerBound(g) && '≥ '}{tokenText(g)} ·
          {' '}{share(volume(g), volume(spend.totals))} of known usage</p>) : <p>Loading spend…</p>}
      {/* biome-ignore lint/a11y/useValidAnchor: Console hash navigation. */}
      {spend && !spend.rows.length && <p>No sessions in the last 7 days.</p>}<a href="#/spend" onClick={() => setOpen(false)}>Open Spend</a>
    </div>}</div>; }
