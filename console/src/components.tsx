import { Range } from './ui/Range';
import { styles } from './styles';
import { duration, modelLabel, stateLabel, sessionTitle, reasonLabel, percentage, share,
  speedLabel, modelDisplay, exact, exactTime, clockTime, plural } from './humanize';
import { Meter } from './ui/Meter';
import { Disclosure } from './ui/Disclosure';
import { Empty } from './ui/Empty';
import { TimeAgo } from './ui/TimeAgo';
import { Num } from './ui/Num';
import { CopyButton } from './ui/CopyButton';
import { memo, useEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import type { Activity, Overview, Session, SessionRow as Worker } from './types';
import { activityKey, benign, conversations, end, failed, live, start, steps, attention, compactTime } from './model';
import { Icon, stateIcon } from './icons';
import { RecordedOutput } from './RecordedOutput';
import { barLayout, stripSummary } from './polish';
import { box, commandIntervals, gaps, position, turnSpeeds } from './geometry';

export const SafeMarkdown = memo(function SafeMarkdown({ text }: { text: string }) {
  return <div className="markdown max-w-[70ch]"><Markdown remarkPlugins={[remarkGfm]} components={{
    img: ({ alt }) => <span className="text-dim">[image omitted{alt ? `: ${alt}` : ''}]</span>,
    a: ({ href, children }) => <a href={href} target="_blank" rel="noopener noreferrer">{children}<Icon name="external"/></a>,
  }}>{text}</Markdown></div>;
});
export function Usage({ row }: { row: Worker }) {
  const tokens = row.tokens && (row.tokens.in != null || row.tokens.out != null)
    ? (row.tokens.in ?? 0) + (row.tokens.out ?? 0) : null;
  const partial = row.usage_incomplete || row.tokens?.in == null || row.tokens?.out == null;
  return <span title={row.tokens
    ? `Input: ${exact(row.tokens.in)}; cached: ${exact(row.tokens.cached)}; output: ${exact(row.tokens.out)}`
    : 'unknown token usage'}>{tokens == null ? '—'
      : <>{partial && '≥'}<Num value={tokens}/><span className="sr-only"> tokens</span></>}</span>;
}
export function Tokens({ row }: { row: Worker }) {
  if (!row.tokens) return <span>unknown token usage</span>;
  const { in: input, cached, out } = row.tokens;

  const lower = row.usage_incomplete === true ? " · incomplete (lower bound)" : "";
  return <span title={`Input: ${exact(input)}; cached: ${exact(cached)}; output: ${exact(out)}`}>
    <Num value={input}/> input ({share(cached, input)} cached) / <Num value={out}/> output{lower}</span>;
}
export function QuotaLimits({ quota, now, heading = 'Codex limits' }: {
  quota: Overview['quota']; now: number; heading?: string;
}) {
  const entries = Object.entries(quota ?? {}).filter(([, reading]) => reading.windows.length);
  return <section className="min-w-0 flex-1 text-xs tabular [.spend-top_&]:min-w-[240px]"
    aria-label={heading}><h2 className="font-sans text-xs font-semibold text-dim">
      {heading}</h2>
    {entries.length ? entries.map(([name, reading]) => <div key={name}>
      <p className="mt-2 text-dim">{Number.isFinite(reading.at)
        ? <>observed <TimeAgo at={reading.at} now={now}/></> : 'observation age unknown'}</p>
      {reading.windows.map(window => {
        const known = typeof window.used === 'number' && Number.isFinite(window.used) && window.used >= 0 && window.used <= 100;
        const hasAge = typeof reading.at === 'number' && Number.isFinite(reading.at);
        const reset = window.resets_at;
        const hasReset = reset != null && Number.isFinite(reset);
        // An old observation or a passed reset cannot establish current headroom.
        const stale = hasAge && (now - reading.at >= 300 || (hasReset && reset <= now));
        const status = !known || !hasAge ? 'unknown' : stale ? 'stale' : window.used >= 80 ? 'low' : 'available';
        return /* biome-ignore lint/a11y/useSemanticElements: Keep existing role and layout. */ <div role="group"
          aria-label={`${window.label} quota ${status}`}
      className={'mt-2 text-xs ' + (status === 'available' ? 'text-ink' : status === 'low'
            ? 'border-l-2 border-warning pl-3 text-warning'
            : 'border-l-2 border-dashed border-dim pl-3 text-dim')} key={window.label}>
          <p title={`${window.used}% used`}>{window.label} · {known ? <><strong>{percentage(100 - window.used)} remaining</strong>
            </> : 'remaining unknown'}</p>
          {known && <Meter label={`${name} ${window.label} used`} value={window.used}/>}
          {status === 'stale' || status === 'unknown' ? <small>{status === 'stale' ? 'Stale' : 'Unknown freshness or usage'}</small> : null}
          <small>{hasReset ? <time dateTime={new Date(reset * 1000).toISOString()}
            title={exactTime(reset)}>
            {reset > now ? `resets in ${duration(reset - now)}` : 'Reset time passed; awaiting observation'}
          </time> : 'Reset time unknown'}</small>
        </div>;
      })}
    </div>) : <Empty>Limit data is unavailable.</Empty>}
  </section>;
}
export function Metrics({ data }: { data: Overview; now?: number }) {
  return <section className="text-xs" aria-label="Measured speed"><h2>Measured speed · last 7 days</h2>
    {data.speed.filter(s => s.turns > 0 && s.tokens_per_s != null && Number.isFinite(s.tokens_per_s)
      && s.tokens_per_s >= 0).map(s => <p className="my-2" key={`${s.harness}:${s.model}`}
        title={`${s.model} · ${s.harness}: ${s.tokens_per_s} tokens/s`}>
        {modelDisplay(s.model, s.harness)} · <strong>{speedLabel(s.tokens_per_s)} median</strong>
        <small>{plural(s.turns, 'turn')} · last {plural(s.window_days, 'day')}</small></p>)}
  </section>;
}

interface TreeProps {
  rows: Worker[]; identities?: Worker[]; now: number; opened: string[]; issues?: Overview['issues'];
}
export function SessionRow({ row, now, issues = [] }: {
  row: Worker; now: number; opened: string[]; issues?: Overview['issues'];
}) {
  const seconds = end(row, now) - start(row), state = attention(row, now, issues);
  const href = `#/session/${row.session_id}`, label = stateLabel(row);
  const age = row.last_activity_at == null ? null : Math.max(0, now - row.last_activity_at);
  return <div className="worker-row relative" data-worker={row.session_id}>
    <a className={`worker-state state-${row.state} ${state.silence ? 'text-warning' : ''}`}
      href={row.state === 'failed' ? `${href}?cmd=error` : href} aria-label={label} title={label}>
      <span className={live(row) && !state.silence && !state.denied ? 'healthy' : ''}>
        <Icon name={state.silence ? 'quiet' : stateIcon(row.state)}/></span></a>
    <a className="worker-title min-w-0 truncate font-medium no-underline" href={href}>{sessionTitle(row)}</a>
    <span className="worker-evidence flex items-center gap-2 text-xs tabular">
      {state.denied && <a href={`${href}?cmd=denied`} className="text-warning" aria-label="Open denied operation"
        title="At least one denial recorded"><Icon name="denied"/> ≥1</a>}
      {state.silence > 0 && <a href={`${href}?cmd=latest`} className="text-warning" title="Open latest activity"
        aria-label={`No activity for ${duration(state.silence)}`}><Icon name="quiet"/> {compactTime(state.silence)}</a>}
      {row.commands.failed > 0 && <a href={`${href}?cmd=failed`} className="text-dim"
        aria-label={`Open failed commands: ${row.commands.failed} of ${row.commands.total}`}>
        <Icon name="terminal"/> {row.commands.failed}/{row.commands.total}</a>}
      {row.problems.some(p => p.startsWith('command policy findings:')) && <a href={`${href}?cmd=policy`}
        aria-label="Open policy findings" title="Recorded policy findings"><Icon name="info"/></a>}
    </span>
    <span className="worker-model truncate text-xs text-dim" title={modelLabel(row)}>
      {modelDisplay(row.actual_model || row.model, row.harness)}</span>
    <span className="worker-elapsed text-xs tabular" role="img" aria-label="Elapsed" title={`${seconds} seconds`}>
      {compactTime(seconds)}</span>
    <span className="worker-age text-xs tabular text-dim" title={age == null ? 'Activity unrecorded' : exactTime(row.last_activity_at!)}>
      {age == null ? '—' : compactTime(age)}</span>
    <span className="worker-tokens text-xs tabular"><Usage row={row}/></span>
  </div>;
}
export function ConversationGroups({ rows, identities = rows, issues = [], ...props }: TreeProps) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  return <div className="worker-groups"><div className="worker-columns worker-row text-xs text-dim" aria-hidden="true">
    {['State', 'Worker', 'Evidence', 'Model', 'Elapsed', 'Activity', 'Tokens'].map(text => <span key={text}>{text}</span>)}
  </div>{conversations(identities).map(group => {
    const workers = group.workers.filter(row => rows.some(visible => visible.session_id === row.session_id))
      .sort((a, b) => attention(a, props.now, issues).tier - attention(b, props.now, issues).tier);
    if (!workers.length) return null;
    const review = workers.filter(row => attention(row, props.now, issues).review).length;
    return <details aria-label={`Conversation ${group.label} ${group.short}`} className="conversation-group" key={group.id}
      open={expanded[group.id] ?? true} onToggle={event => {
        const value = event.currentTarget.open;
        setExpanded(previous => (previous[group.id] ?? true) === value ? previous : { ...previous, [group.id]: value });
      }}>
      <summary className="conversation-heading text-xs">
        <Icon name={(expanded[group.id] ?? true) ? 'expanded' : 'collapsed'}/>
        <span className="min-w-0 truncate"><strong>{group.label}</strong> <span className="text-dim">{group.host}</span>
          {' '}<span className="conversation-id text-dim" title={group.id}>{group.short}</span></span>
        <span className="text-right text-dim">{workers.filter(live).length} live · {review} to review</span>
      </summary>
      {group.id && <CopyButton text={group.id} label="Copy launcher ID"/>}
      {(expanded[group.id] ?? true) && <div className="group-workers">{workers.map(row =>
        <SessionRow key={row.session_id} row={row} issues={issues} {...props}/>)}</div>}
    </details>;
  })}</div>;
}
export function History({ rows, omitted = 0, search, ...props }: TreeProps & {
  omitted?: number; search?: [string, string, (query: string, filter: string) => void];
}) {
  const [local, setLocal] = useState(['', 'All']);
  const [query = '', filter = 'All'] = search ?? local;
  const change = (q: string, f: string) => search ? search[2](q, f) : setLocal([q, f]);
  const history = rows.filter(row => !live(row));
  const matches = history.filter(row => `${row.title} ${row.owner_label} ${row.owner} ${row.parent_id} ${row.session_id}`.toLowerCase()
    .includes(query.toLowerCase()) && (filter === 'All' || (filter === 'Problems' ? attention(row, props.now, props.issues).review
      : filter === 'Finished' ? row.state === 'done' : row.state === 'stopped')))
    .sort((a, b) => end(b, props.now) - end(a, props.now));
  return <section className={styles.page} aria-label="History">
    <h1>History · 30 days</h1><p className={styles.meta}>{plural(history.length, 'loaded session')} · retained by creation date</p>
    {omitted > 0 && <p className="text-xs text-warning">{plural(omitted, 'older session')} not shown</p>}
    <label className={`my-3 block ${styles.meta}`}>Search history
      <input className="mt-1 block w-full p-2" type="search" placeholder="Title, owner, or session ID"
        value={query} onChange={event => change(event.target.value, filter)}/>
    </label>
    <fieldset className="mb-4 flex flex-wrap gap-2" aria-label="History filters">{['All', 'Problems', 'Finished', 'Stopped'].map(value =>
      <button type="button" key={value} aria-pressed={filter === value} onClick={() => change(query, value)}>{value}</button>)}</fieldset>
    <ConversationGroups rows={matches} identities={rows} {...props}/>
    {!matches.length && <Empty>{history.length ? 'No sessions match your search.' : 'No history in the last 30 days.'}</Empty>}
    {(query || filter !== 'All') && <button type="button" className="mt-3"
      onClick={() => { change('', 'All'); }}>Clear filters</button>}
  </section>;
}
export const CommandRow = memo(function CommandRow({ item, offset, sessionId, selected = false, now }: {
  item: Activity; offset: number; sessionId?: string; selected?: boolean; now?: number;
}) {
  const [open, setOpen] = useState(failed(item));
  const [touched, setTouched] = useState(false);
// biome-ignore lint/correctness/useExhaustiveDependencies: Keep current effect scheduling.
  useEffect(() => { if (failed(item) && !touched) setOpen(true); }, [item.reason, item.x, item.s, touched]);
  const seconds = item.d != null ? item.d / 1000 : item.s === 'running' && now != null ? now - item.at : null;
  const label = item.s === 'running' ? 'Working' : reasonLabel(item.reason);
  return <details id={`activity-${activityKey(item)}`}
    className={`command border-b text-base ${
      failed(item) ? 'border-l-[3px] border-l-destructive' : ''}`}
    open={open} aria-label={item.t} data-selected={selected || undefined}
    onToggle={e => {
      const value = e.currentTarget.open;
      if (value !== open) { setTouched(true); setOpen(value); }
    }}>
    <summary className="flex flex-wrap items-center gap-2 px-3 py-3 compact:py-2">
      <code className="min-w-0 flex-1 bg-transparent p-0 wrap-anywhere">{item.t}</code>
      {/* biome-ignore lint/a11y/useAriaPropsSupportedByRole: Keep existing accessible markup. */}<span title={label} aria-label={label}
        className={failed(item) ? 'text-destructive' : item.reason === 'ok' ? 'text-success' : 'text-dim'}>
        {item.s === 'running' ? 'Working' : failed(item) ? 'Failed'
          : item.reason === 'ok' ? '✓' : benign(item) ? reasonLabel(item.reason) : 'Unknown'}</span>
      <span className="shrink-0 tabular text-dim" title={seconds != null ? `${seconds} seconds` : undefined}>
        {seconds != null ? duration(seconds, 'under a second') : 'unknown duration'}</span>
    </summary>
    <div className={`flex flex-wrap items-center gap-x-3 gap-y-2 p-3 ${styles.meta}`}>
      <span title={`${item.at - offset} seconds`}>After {duration(item.at - offset, '0 sec')}</span>
      <span>{item.x == null ? 'exit unknown' : `exit ${item.x}`}{benign(item) ? ' (neutral)' : ''}</span>
      <CopyButton text={item.t} label="Copy command" visible/>
      <CopyButton text={item.o ?? ''} label="Copy output" visible/>
      {sessionId && <CopyButton text={`${location.href.split('#')[0]}#/session/${sessionId}?cmd=${item.n}`}
        label="Copy link" visible/>}
    </div>
    <RecordedOutput output={item.o}/>
    {item.cut && <p className="px-4 py-2 text-xs text-warning">Only the last 1,500 recorded characters are available.</p>}
  </details>;
});
function Axis({ from, to, elapsed = false }: { from: number; to: number; elapsed?: boolean }) {
  return <div className="mb-2 flex justify-between text-xs tabular text-dim">
    {[0, .25, .5, .75, 1].map(t => <span key={t}
    className={t === .25 || t === .75 ? 'hidden md:inline' : undefined}
    title={elapsed ? `${(to - from) * t} seconds` : exactTime(from + (to - from) * t)}
    style={!elapsed && t === 1 ? { visibility: 'hidden' } : undefined}>
    {elapsed ? duration((to - from) * t)
      : clockTime(from + (to - from) * t)}
  </span>)}</div>;
}
export function Timeline({ row, activity = [], from, to, detail = false, onCommand }: {
  row: Worker; activity?: Activity[]; from: number; to: number; detail?: boolean; onCommand?: (item: Activity) => void;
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
  if (rowTo < from || rowFrom > to) return <p className={`text-dim ${styles.meta}`}>Outside this range</p>;
  const scale = viewport / 100;
  const span = box({ start: rowFrom, end: rowTo }, from, to);
  const layout = barLayout(span.left * scale, span.width * scale, viewport, stateLabel(row));
  const commands = detail ? commandIntervals(activity, rowFrom, rowTo) : [];
  const last = row.last_activity_at;
  const tail = last != null && ((row.ended_at != null && last < row.ended_at) || (live(row) && to - last >= 120))
    ? [{ start: Math.max(rowFrom, last), end: rowTo }].filter(gap => gap.end > gap.start) : [];
  const unknown = detail ? gaps(commands, rowFrom, rowTo) : tail;
  const description = `${stateLabel(row)} · start ${new Date(start(row) * 1000).toISOString()}`
    + ` · end ${new Date(end(row, to) * 1000).toISOString()} · duration ${duration(end(row, to) - start(row))}`
    + ` (${end(row, to) - start(row)} seconds)`;
  const problems = row.state === 'done' && row.problems.length ? 'state-problems' : '';
  return /* biome-ignore lint/a11y/useSemanticElements: Keep existing role and layout. */ <svg ref={svg}
    className="timeline block h-[50px] w-full overflow-visible"
    viewBox={`0 0 ${viewport} 50`} preserveAspectRatio="none"
    role="group" aria-label={`${row.title}: ${description}`}>
    {[0, .25, .5, .75, 1].map(t => <line className="gridline" key={t} x1={t * viewport} x2={t * viewport} y1="0" y2="50"/>)}
    <rect aria-label={description} className={`span ${detail ? 'detail-span' : ''} state-${row.state} ${problems}`}
      x={layout.x} width={layout.width} y="13" height="24" rx="3"><title>{description}</title></rect>
    {unknown.map((gap, i) => {
      const b = box(gap, from, to);
      return <rect /* biome-ignore lint/suspicious/noArrayIndexKey: Keep positional identity. */ key={i} fill="url(#hatch)"
        x={b.left * scale} width={b.width * scale} y="13" height="24">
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
    {!detail && row.commands.failed > 0 && <text className="failure-pin" x="4" y="11">
      {plural(row.commands.failed, 'failed command')}<title>Exact failure times unavailable in overview</title>
    </text>}
  </svg>;
}

export function TimelineDefinitions() {
  return <svg className="absolute size-0 overflow-hidden" aria-hidden="true"><defs>
    <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse">
      <path d="M-2 2L2 -2M0 8L8 0M6 10L10 6" stroke="currentColor" strokeWidth="1"/>
    </pattern>
  </defs></svg>;
}
export function Swimlanes({ rows, now, session, onCommand }: {
  rows: Worker[]; now: number; session?: Session; onCommand?: (item: Activity) => void;
}) {
  const [range, setRange] = useState(1800);
  const from = now - range;
  const visible = rows.filter(row => live(row) || (row.ended_at ?? row.last_activity_at ?? 0) >= from);
  return <section className="mb-6 min-w-0 lg:col-span-2 compact:mb-4" aria-label="Shared clock">
    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
      <h2>Shared clock</h2>
      <Range label="Timeline range" value={range} onChange={setRange}
        options={[[1800, '30 min'], [7200, '2 hours'], [43200, '12 hours']]}/>
    </div>
    <div className="md:pl-[196px]"><Axis from={from} to={now}/></div>
    <div className="relative border-r border-primary">
      <span className="absolute -top-6 right-1 text-xs text-primary">now</span>
      {visible.map(row => <div className="grid items-center border-t py-2 compact:py-1 md:grid-cols-[180px_minmax(0,1fr)] md:gap-4"
        key={row.session_id}>
        <a className="text-xs font-medium wrap-anywhere" href={`#/session/${row.session_id}`}>
          {sessionTitle(row)}
          {session?.session_id === row.session_id && <small>{stateLabel(row)}</small>}
        </a>
        <Timeline row={row} from={from} to={now} activity={session?.session_id === row.session_id ? session.activity : []}
          detail={session?.session_id === row.session_id} onCommand={onCommand}/>
      </div>)}
    </div>
    {!visible.length && <p className="text-dim">No workers in this range.</p>}

  </section>;
}
export function SessionStrip({ session, now, onCommand }: { session: Session; now: number; onCommand: (item: Activity) => void }) {
  const from = start(session), to = Math.max(from, end(session, now));
  const summary = stripSummary(session.activity, from, to);
  return <section aria-label="Session strip" className="session-strip mb-6 [&>h2]:mb-3 [&>p]:mt-2 compact:mb-4">
    <h2>Session strip</h2><Axis from={from} to={to} elapsed/>
    <Timeline row={session} activity={session.activity} from={from} to={to} detail onCommand={onCommand}/>
    <p className={styles.meta}>
      {plural(summary.commands, 'command')}, <span className={summary.failed ? 'bad' : ''}>{summary.failed} failed</span>,
      {' '}{plural(summary.messages, 'message')}; {percentage(summary.percent)} of {duration(to - from)} observed.
      {' '}<span className={styles.hatch}/> unobserved · ▰ command · │ message
    </p>
  </section>;
}
export function TurnChart({ session }: { session: Session }) {
  const speeds = turnSpeeds(session.turns);
  const max = Math.max(1, ...speeds.map(t => t.speed));
  if (!session.turns.length) return null;
  return <section className="my-4 [&_summary]:text-xs [&_summary]:text-dim"><h2>Turn speed</h2>
    <p className={styles.meta}>
      Output tokens/s · {plural(speeds.length, 'measured turn')} from {plural(session.turns.length, 'token event')}
      {' · '}first event has no speed{speeds.length < 5 ? ' · few turns' : ''}
    </p>
    {speeds.length ? <>
      <svg className="mt-3 block h-[100px] w-full" viewBox="0 0 600 100" role="img" aria-label="Output tokens per second by turn">
        <text className="chart-label" x="0" y="12">{speedLabel(max)}</text>
        <text className="chart-label" x="0" y="96">0</text>
        <line className="gridline" x1="40" x2="600" y1="80" y2="80"/>
        {speeds.map((turn, i) => <rect /* biome-ignore lint/suspicious/noArrayIndexKey: Keep positional identity. */ key={`${turn.at}:${i}`}
          className="turn-bar"
          x={40 + i * 560 / speeds.length} y={80 - turn.speed / max * 60}
          width={Math.max(1, 560 / speeds.length - 4)} height={turn.speed / max * 60}>
          <title>Turn {i + 2}: {turn.speed} tokens/s</title>
        </rect>)}
      </svg>
      <Disclosure title="Turn values"><ol className="list-decimal pl-6 text-xs">
        {speeds.map((turn, i) => <li /* biome-ignore lint/suspicious/noArrayIndexKey: Keep positional identity. */ key={i}
          title={`${turn.speed} tokens/s`}>
        Turn {i + 2}: {speedLabel(turn.speed)}
      </li>)}</ol></Disclosure>
    </> : <p className="text-dim">Two timestamped turns are needed to measure speed.</p>}
  </section>;
}
