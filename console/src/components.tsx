import { memo, useEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { Activity, Overview, Session, SessionRow } from './types';
import {
  activityKey, age, benign, duration, end, failed, live, modelLabel, number, resetDuration, start, stateLabel, steps, troubled,
} from './model';
import { api } from './api';
import { Icon, commandIcon, issueIcon, stateIcon } from './icons';
import { RecordedOutput } from './RecordedOutput';
import { barLayout, groupIssues, issueEvidence, plural, quietLabel, stripSummary } from './polish';
import { box, commandIntervals, gaps, position, turnSpeeds } from './geometry';

export const SafeMarkdown = memo(function SafeMarkdown({ text }: { text: string }) {
  return <div className="markdown"><Markdown remarkPlugins={[remarkGfm]} components={{
    img: ({ alt }) => <span className="muted">[image omitted{alt ? `: ${alt}` : ''}]</span>,
    a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}<Icon name="external"/></a>,
  }}>{text}</Markdown></div>;
});
export function Copy({ text, label = 'Copy' }: { text: string; label?: string }) {
  const [status, setStatus] = useState('');
  useEffect(() => {
    if (!status) return;
    const timer = setTimeout(() => setStatus(''), 2500);
    return () => clearTimeout(timer);
  }, [status]);
  const copy = () => navigator.clipboard?.writeText(text).then(
    () => setStatus('Copied'), () => setStatus('Copy failed'),
  ) ?? setStatus('Copy unavailable');
  return <span className="copy-control">
    <button onClick={copy}><Icon name="copy"/>{label}</button><span role="status">{status}</span>
  </span>;
}
export function StateBadge({ row }: { row: SessionRow }) {
  const problems = row.state === 'done' && row.problems.length ? 'state-problems' : '';
  return <span className={`state state-${row.state} ${problems}`}><Icon name={stateIcon(row.state)}/>{stateLabel(row)}</span>;
}
export function Tokens({ row }: { row: SessionRow }) {
  if (!row.tokens) return <span>unknown token usage</span>;
  const { in: input, cached, out } = row.tokens;
  const share = input != null && input > 0 && cached != null ? `${Math.round(cached / input * 100)}%` : 'unknown';
  const lower = row.usage_incomplete === true ? " · incomplete (lower bound)" : "";
  return <span>{number(input)} in ({share} cached) / {number(out)} out{lower}</span>;
}
function IssueDetail({ issue }: { issue: Overview['issues'][number] }) {
  const [open, setOpen] = useState(false);
  const [evidence, setEvidence] = useState<string>();
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setEvidence(undefined);
    void api.session(issue.session, 0, controller.signal).then(session => {
      if (!controller.signal.aborted) setEvidence(issueEvidence(session.activity, issue.kind) ?? 'No matching command detail recorded.');
    }).catch(() => { if (!controller.signal.aborted) setEvidence('Could not load command detail. Close and reopen to retry.'); });
    return () => controller.abort();
  }, [open, issue.session, issue.kind]);
  return <details className="issue-detail" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{issue.text}</summary>{open && <pre>{evidence ?? 'Loading command detail…'}</pre>}
  </details>;
}
export function Issues({ issues, rows = [] }: { issues: Overview['issues']; rows?: SessionRow[] }) {
  const [expanded, setExpanded] = useState(false);
  const groups = groupIssues(issues, rows);
  return <section className="issues" aria-label="Issues">
    <h2 className="eyebrow">Attention</h2>
    {issues.length ? <>
      <ul>{(expanded ? groups : groups.slice(0, 5)).map(({ session, row, reasons }) => <li key={session}>
        <div className="issue-heading">{session ? <a href={`#/session/${session}`}>
          <span className="issue-title">{row?.title || session}</span>
        </a> : <strong>Codex limits</strong>}
          {row && <span className="meta">{live(row) ? 'Current worker' : 'Historical session'}</span>}
        </div>
        {reasons.map((issue, i) => <div className="issue-reason" key={`${issue.kind}:${i}`}>
          <span className="issue-kind"><Icon name={issueIcon(issue.kind)}/>{issue.kind}</span>
          {['denied', 'crashed', 'failing'].includes(issue.kind) && session
            ? <IssueDetail issue={issue}/> : <span className="meta">{issue.text}</span>}
        </div>)}
      </li>)}</ul>
      {groups.length > 5 && <button aria-expanded={expanded} onClick={() => setExpanded(value => !value)}>
        {expanded ? 'Show less' : `+${groups.length - 5} more`}
      </button>}
    </> : <p className="muted">No recorded issues</p>}
  </section>;
}
export function QuotaLimits({ quota, now, heading = 'Codex limits' }: {
  quota: Overview['quota']; now: number; heading?: string;
}) {
  const entries = Object.entries(quota ?? {}).filter(([, reading]) => reading.windows.length);
  return <section className="limit-block" aria-label={heading}><h2 className="eyebrow">{heading}</h2>
    <p className="meta">observed limit use, not cost</p>
    {entries.length ? entries.map(([name, reading]) => <div key={name}>
      {reading.windows.map(window => {
        const known = typeof window.used === 'number' && Number.isFinite(window.used) && window.used >= 0 && window.used <= 100;
        const hasAge = typeof reading.at === 'number' && Number.isFinite(reading.at);
        const reset = window.resets_at;
        const hasReset = reset != null && Number.isFinite(reset);
        // An old observation or a passed reset cannot establish current headroom.
        const stale = hasAge && (now - reading.at >= 300 || (hasReset && reset <= now));
        const status = !known || !hasAge ? 'unknown' : stale ? 'stale' : window.used >= 80 ? 'low' : 'available';
        return <div className={`limit limit-${status}`} key={window.label}>
          <p>{window.label} · {known ? <><strong>{Math.round(100 - window.used)}% remaining</strong>
            {' · '}{Math.round(window.used)}% used</> : 'remaining unknown'}</p>
          {known && <progress aria-label={`${name} ${window.label} used`} max="100" value={window.used}/>}
          <small>{status === 'stale' ? 'Stale · ' : status === 'unknown' ? 'Unknown freshness or usage · ' : ''}
            {hasAge ? `observed ${age(reading.at, now)}` : 'observation age unknown'}</small>
          <small>{hasReset ? <time dateTime={new Date(reset * 1000).toISOString()}
            title={new Date(reset * 1000).toLocaleString()}>
            {reset > now ? `resets in ${resetDuration(reset - now)}` : 'Reset time passed; awaiting observation'}
          </time> : 'Reset time unknown'}</small>
        </div>;
      })}
    </div>) : <p className="limit-unavailable muted">Limit data unavailable</p>}
  </section>;
}
export function Metrics({ data, now }: { data: Overview; now: number }) {
  const models = [...new Map(data.rows.map(row => [
    `${row.harness}:${row.actual_model || row.model}`, { model: row.actual_model || row.model, harness: row.harness },
  ])).values()];
  for (const speed of data.speed) {
    if (!models.some(m => m.model === speed.model && m.harness === speed.harness)) models.push(speed);
  }
  const sampled = data.speed.filter(speed => speed.tokens_per_s != null && Number.isFinite(speed.tokens_per_s)
    && speed.tokens_per_s >= 0 && speed.turns > 0);
  const missing = models.filter(model => !sampled.some(speed => speed.model === model.model && speed.harness === model.harness));
  return <section className="metrics" aria-label="Limits and real-work speed">
    <QuotaLimits quota={data.quota} now={now}/>
    <section className="speeds" aria-label="Measured speed"><h2 className="eyebrow">Measured speed</h2>
      {sampled.map(speed => <div className="speed-tile" key={`${speed.harness}:${speed.model}`}>
        <span className="meta"><Icon name="model"/>{speed.harness} / {speed.model || 'default'}</span>
        <strong>{speed.tokens_per_s!.toFixed(1)} tokens/s median</strong>
        <small>{plural(speed.turns, 'turn')} · last {plural(speed.window_days, 'day')}</small>
      </div>)}
      {!sampled.length && <p className="meta">No measured speed yet.</p>}
      {!!missing.length && <details className="speed-missing"><summary>{plural(missing.length, 'model')} without speed samples</summary>
        {missing.map(model => <p key={`${model.harness}:${model.model}`}>
          {model.harness} / {model.model || 'default'} · no data
        </p>)}
      </details>}
    </section>
  </section>;
}
interface TreeProps { rows: SessionRow[]; now: number; opened: string[]; selected?: string; compact?: boolean; active?: boolean }
function SessionLink({ row, now, opened, selected, compact }: Omit<TreeProps, 'rows'> & { row: SessionRow }) {
  return <a className={`session-row ${compact ? 'compact' : ''}`} href={`#/session/${row.session_id}`}
    aria-current={selected === row.session_id ? 'page' : undefined}>
    <span className="row-title">
      {!compact && troubled(row) && !opened.includes(row.session_id) && <span className="amber-dot" aria-label="Unopened problem"/>}
      {row.title || row.session_id}
    </span>
    {compact ? <span className="compact-state">
      <Icon name={stateIcon(row.state)}/><span>{stateLabel(row)} · </span>
      <span aria-label="Elapsed">{duration(end(row, now) - start(row))}</span>
    </span> : <>
    <span className="row-model"><Icon name="model"/>{modelLabel(row)} · {row.role} · {row.effort}</span>
    <span className="row-state"><StateBadge row={row}/><span>
      elapsed {duration(end(row, now) - start(row))} · {quietLabel(row, now)
        ? <span className="warn">{quietLabel(row, now)}</span>
        : <>activity {row.last_activity_at ? age(row.last_activity_at, now) : 'unrecorded'}</>}
    </span></span></>}
    {!compact && <span className="row-stats">
      <Tokens row={row}/> · {row.commands.failed} failed / {plural(row.commands.total, 'command')}
    </span>}
  </a>;
}
export function SessionTree({ rows, active = true, ...props }: TreeProps) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  if (!active) return null;
  const sorted = [...rows].sort((a, b) => Number(live(b)) - Number(live(a))
    || b.created_at - a.created_at || a.session_id.localeCompare(b.session_id));
  const roots = sorted.filter(row => !row.parent_id || !rows.some(r => r.session_id === row.parent_id));
  const groups = new Map<string, SessionRow[]>();
  for (const row of roots) groups.set(row.owner_label || 'Unknown owner', [...groups.get(row.owner_label || 'Unknown owner') ?? [], row]);
  const descendants = (roots: SessionRow[], seen = new Set<string>()): SessionRow[] => roots.flatMap(row => {
    if (seen.has(row.session_id)) return [];
    seen.add(row.session_id);
    return [row, ...descendants(sorted.filter(child => child.parent_id === row.session_id), seen)];
  });
  const render = (row: SessionRow, ancestors: Set<string>): React.ReactNode => <li key={row.session_id}>
    <SessionLink row={row} {...props}/>
    {!ancestors.has(row.session_id) && sorted.some(r => r.parent_id === row.session_id) && <ul>
      {sorted.filter(r => r.parent_id === row.session_id).map(child => render(child, new Set([...ancestors, row.session_id])))}
    </ul>}
  </li>;
  return <div className="session-tree">{[...groups].sort(([a], [b]) => a.localeCompare(b)).map(([owner, children]) => {
    const workers = descendants(children);
    return <details className="owner" key={owner} open={expanded[owner] ?? true}
      onToggle={event => {
        const value = event.currentTarget.open;
        setExpanded(previous => (previous[owner] ?? true) === value ? previous : { ...previous, [owner]: value });
      }}>
      <summary>{owner} <span className="muted">({workers.length})</span>
        {!props.compact && <span className="owner-counts"> · {workers.filter(live).length} running
          {' · '}{workers.filter(troubled).length} with problems</span>}
      </summary>
      {(expanded[owner] ?? true) && <ul>{children.map(row => render(row, new Set()))}</ul>}
    </details>;
  })}</div>;
}
export function History({ rows, omitted = 0, ...props }: TreeProps & { omitted?: number }) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const history = rows.filter(row => !live(row));
  const matches = !open ? [] : history.filter(row =>
    `${row.title} ${row.owner_label} ${row.session_id}`.toLowerCase().includes(query.toLowerCase()));
  return <details className="history" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>History · 30 days <span className="muted">({history.length})</span></summary>
    {omitted > 0 && <p className="muted empty-small">{omitted} older sessions not shown</p>}
    <label className="search-label">Search history
      <input type="search" placeholder="Title, owner, or session ID" value={query} onChange={event => setQuery(event.target.value)}/>
    </label>
    <SessionTree rows={open ? matches : []} active={open} {...props}/>
    {open && !matches.length && <p className="muted empty-small">No matching sessions.</p>}
  </details>;
}
export const CommandCard = memo(function CommandCard({ item, offset, sessionId, selected = false }: {
  item: Activity; offset: number; sessionId?: string; selected?: boolean;
}) {
  const [open, setOpen] = useState(failed(item));
  const [touched, setTouched] = useState(false);
  useEffect(() => { if (failed(item) && !touched) setOpen(true); }, [item.reason, item.x, item.s, touched]);
  const label = item.s === 'running' ? 'running' : benign(item) ? `${item.reason} · neutral` : item.reason ?? 'unknown';
  return <details id={`activity-${activityKey(item)}`}
    className={`command ${failed(item) ? 'failed' : ''} ${selected ? 'selected-command' : ''}`} open={open}
    onToggle={e => {
      const value = e.currentTarget.open;
      if (value !== open) { setTouched(true); setOpen(value); }
    }}>
    <summary>
      <Icon name={commandIcon(item)}/><code>{item.t}</code>
      <span className="command-meta">
        <span>{label}</span><span>+{duration(item.at - offset)}</span>
        <span>{item.d != null ? `duration ${duration(item.d / 1000)}` : 'duration unrecorded'}</span>
        <span>{item.x == null ? 'exit unknown' : `exit ${item.x}`}{benign(item) ? ' (neutral)' : ''}</span>
        <span>{item.o === undefined ? 'size unrecorded' : `${item.o.length.toLocaleString()} recorded chars`}</span>
      </span>
    </summary>
    <RecordedOutput output={item.o}/>
    {item.cut && <p className="cut-note">cut · showing the recorded output tail (up to 1,500 characters)</p>}
    <div className="command-actions"><Copy text={item.t} label="Copy command"/>
    <Copy text={item.o ?? ''} label="Copy output"/>
    {sessionId && <Copy text={`${location.href.split('#')[0]}#/session/${sessionId}?cmd=${item.n}`} label="Copy link"/>}</div>
  </details>;
});
function Axis({ from, to, elapsed = false }: { from: number; to: number; elapsed?: boolean }) {
  return <div className="axis">{[0, .25, .5, .75, 1].map(t => <span key={t}
    style={!elapsed && t === 1 ? { visibility: 'hidden' } : undefined}>
    {elapsed ? duration((to - from) * t)
      : new Date((from + (to - from) * t) * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' })}
  </span>)}</div>;
}
export function Timeline({ row, activity = [], from, to, detail = false, onCommand }: {
  row: SessionRow; activity?: Activity[]; from: number; to: number; detail?: boolean; onCommand?: (item: Activity) => void;
}) {
  const svg = useRef<SVGSVGElement>(null);
  const [viewport, setViewport] = useState(1000);
  useEffect(() => {
    const element = svg.current;
    if (!element) return;
    const measure = () => { const width = element.getBoundingClientRect().width; if (width > 0) setViewport(width); };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(measure); observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const rowFrom = Math.max(from, start(row)), rowTo = Math.min(to, end(row, to));
  if (rowTo < from || rowFrom > to) return <p className="muted meta">Outside this range</p>;
  const scale = viewport / 100;
  const span = box({ start: rowFrom, end: rowTo }, from, to);
  const layout = barLayout(span.left * scale, span.width * scale, viewport, stateLabel(row));
  const commands = detail ? commandIntervals(activity, rowFrom, rowTo) : [];
  const last = row.last_activity_at;
  const tail = last != null && ((row.ended_at != null && last < row.ended_at) || (live(row) && to - last >= 120))
    ? [{ start: Math.max(rowFrom, last), end: rowTo }].filter(gap => gap.end > gap.start) : [];
  const unknown = detail ? gaps(commands, rowFrom, rowTo) : tail;
  const description = `${stateLabel(row)} · start ${new Date(start(row) * 1000).toISOString()}`
    + ` · end ${new Date(end(row, to) * 1000).toISOString()} · duration ${duration(end(row, to) - start(row))}`;
  const problems = row.state === 'done' && row.problems.length ? 'state-problems' : '';
  return <svg ref={svg} className="timeline" viewBox={`0 0 ${viewport} 50`} preserveAspectRatio="none"
    role="group" aria-label={`${row.title}: ${description}`}>
    {[0, .25, .5, .75, 1].map(t => <line className="gridline" key={t} x1={t * viewport} x2={t * viewport} y1="0" y2="50"/>)}
    <rect aria-label={description} className={`span ${detail ? 'detail-span' : ''} state-${row.state} ${problems}`}
      x={layout.x} width={layout.width} y="13" height="24" rx="3"><title>{description}</title></rect>
    {unknown.map((gap, i) => {
      const b = box(gap, from, to);
      return <rect key={i} fill="url(#hatch)" x={b.left * scale} width={b.width * scale} y="13" height="24">
        <title>unobserved · {duration(gap.end - gap.start)}</title>
      </rect>;
    })}
    {!detail && <text className="span-label" data-placement={layout.placement}
      textAnchor={layout.anchor} x={layout.labelX} y="29">{stateLabel(row)}</text>}
    {live(row) && <line className="live-edge" x1={layout.x + layout.width} x2={layout.x + layout.width} y1="12" y2="38"/>}
    {commands.map(command => {
      const b = box(command, from, to);
      const width = Math.max(4, b.width * scale);
      return <a key={activityKey(command.item)} href={`#activity-${activityKey(command.item)}`}
        aria-label={`Go to command: ${command.item.t}`} onClick={event => {
          event.preventDefault(); onCommand?.(command.item);
        }}>
        <rect className={`command-block ${failed(command.item) ? 'failure-block' : ''}`}
          x={Math.max(0, Math.min(b.left * scale, viewport - width))} width={width} y="11" height="28"/>
        <title>{command.item.t} · {duration(command.end - command.start)}</title>
      </a>;
    })}
    {detail && steps(activity).filter(i => i.k === 'message' && i.at >= from && i.at <= to).map(item => <line
      className="message-tick" key={activityKey(item)} x1={position(item.at, from, to) * scale}
      x2={position(item.at, from, to) * scale} y1="3" y2="46">
      <title>Message · +{duration(item.at - start(row))}</title>
    </line>)}
    {!detail && row.commands.failed > 0 && <text className="failure-pin"
      x={Math.min(viewport - 12, position(row.last_activity_at ?? rowTo, from, to) * scale)} y="11">
      ▼<title>{plural(row.commands.failed, 'failed command')}; exact times unavailable in overview</title>
    </text>}
  </svg>;
}

export function TimelineDefinitions() {
  return <svg className="definitions" aria-hidden="true"><defs>
    <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse">
      <path d="M-2 2L2 -2M0 8L8 0M6 10L10 6" stroke="currentColor" strokeWidth="1"/>
    </pattern>
  </defs></svg>;
}
export function Swimlanes({ rows, now, session, onCommand }: {
  rows: SessionRow[]; now: number; session?: Session; onCommand?: (item: Activity) => void;
}) {
  const [range, setRange] = useState(1800);
  const from = now - range;
  const visible = rows.filter(row => live(row) || (row.ended_at ?? row.last_activity_at ?? 0) >= from);
  return <section className="swimlanes">
    <div className="section-top">
      <div><h2>Shared clock</h2><p className="meta">One wall clock · session spans and recorded evidence</p></div>
      <div className="range" aria-label="Timeline range">
        {[[1800, '30m'], [7200, '2h'], [43200, '12h']].map(([seconds, label]) => <button key={seconds}
          aria-pressed={range === seconds} onClick={() => setRange(Number(seconds))}>{label}</button>)}
      </div>
    </div>
    <div className="swim-scroll"><div className="swim-inner">
      <div className="lane-axis"><span>Worker</span><Axis from={from} to={now}/></div>
      <div className="lane-body">
        <div className="now-line"><span>now</span></div>
        {visible.map(row => <div className="lane" key={row.session_id}>
          <a href={`#/session/${row.session_id}`}><strong>{row.title}</strong>
            <small>{stateLabel(row)}{row.commands.failed ? ` · ${row.commands.failed} failed` : ''}</small>
          </a>
          <Timeline row={row} from={from} to={now} activity={session?.session_id === row.session_id ? session.activity : []}
            detail={session?.session_id === row.session_id} onCommand={onCommand}/>
        </div>)}
      </div>
    </div></div>
    {!visible.length && <p className="muted">No workers in this range.</p>}
    <p className="legend"><span className="hatch-swatch"/> unobserved <span>▰ command (opened session only)</span>
      {' '}<span>│ message</span> <span className="bad">▼ failure</span>
    </p>
    <p className="meta">Overview pins mark the last recorded activity, not exact failure times. Open a session for command detail.</p>
  </section>;
}
export function SessionStrip({ session, now, onCommand }: { session: Session; now: number; onCommand: (item: Activity) => void }) {
  const from = start(session), to = Math.max(from, end(session, now));
  const summary = stripSummary(session.activity, from, to);
  return <section className="session-strip">
    <h2>Session strip</h2><Axis from={from} to={to} elapsed/>
    <Timeline row={session} activity={session.activity} from={from} to={to} detail onCommand={onCommand}/>
    <p className="meta">
      {plural(summary.commands, 'command')}, <span className={summary.failed ? 'bad' : ''}>{summary.failed} failed</span>,
      {' '}{plural(summary.messages, 'message')}; {summary.percent}% of {duration(to - from)} observed.
      {' '}<span className="hatch-swatch"/> unobserved · ▰ command · │ message
    </p>
  </section>;
}
export function TurnChart({ session }: { session: Session }) {
  const speeds = turnSpeeds(session.turns);
  const max = Math.max(1, ...speeds.map(t => t.speed));
  if (!session.turns.length) return null;
  return <section className="turn-chart"><h2>Turn speed</h2>
    <p className="meta">
      Output tokens/s · {plural(speeds.length, 'measured turn')} from {plural(session.turns.length, 'token event')}
      {' · '}first event has no speed{speeds.length < 5 ? ' · few turns' : ''}
    </p>
    {speeds.length ? <>
      <svg viewBox="0 0 600 100" role="img" aria-label="Output tokens per second by turn">
        <text className="chart-label" x="0" y="12">{max.toFixed(1)} tokens/s</text>
        <text className="chart-label" x="0" y="96">0</text>
        <line className="gridline" x1="40" x2="600" y1="80" y2="80"/>
        {speeds.map((turn, i) => <rect key={`${turn.at}:${i}`} className="turn-bar"
          x={40 + i * 560 / speeds.length} y={80 - turn.speed / max * 60}
          width={Math.max(1, 560 / speeds.length - 4)} height={turn.speed / max * 60}>
          <title>Turn {i + 2}: {turn.speed.toFixed(1)} tokens/s</title>
        </rect>)}
      </svg>
      <details><summary>Turn values</summary><ol>{speeds.map((turn, i) => <li key={i}>
        Turn {i + 2}: {turn.speed.toFixed(1)} tokens/s
      </li>)}</ol></details>
    </> : <p className="muted">Two timestamped turns are needed to measure speed.</p>}
  </section>;
}
