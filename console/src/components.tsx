import { memo, useEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { api } from './api';
import { box, commandIntervals, gaps, position, turnSpeeds } from './geometry';
import {
  clockTime,
  duration,
  exact,
  exactTime,
  modelDisplay,
  modelLabel,
  ownerLabel,
  percentage,
  plural,
  reasonLabel,
  roleLabel,
  sessionTitle,
  share,
  speedLabel,
  stateLabel,
} from './humanize';
import { commandIcon, Icon, issueIcon } from './icons';
import { activityKey, benign, end, failed, live, start, steps, troubled } from './model';
import { barLayout, groupIssues, issueEvidence, quietLabel, stripSummary } from './polish';
import { RecordedOutput } from './RecordedOutput';
import { styles } from './styles';
import type { Activity, Overview, Session, SessionRow } from './types';
import { CopyButton } from './ui/CopyButton';
import { Disclosure } from './ui/Disclosure';
import { Empty } from './ui/Empty';
import { Meter } from './ui/Meter';
import { Num } from './ui/Num';
import { Range } from './ui/Range';
import { Row } from './ui/Row';
import { StatusPill } from './ui/StatusPill';
import { TimeAgo } from './ui/TimeAgo';

export const SafeMarkdown = memo(function SafeMarkdown({ text }: { text: string }) {
  return (
    <div className="markdown max-w-[72ch]">
      <Markdown
        remarkPlugins={[remarkGfm]}
        components={{
          img: ({ alt }) => <span className="text-dim">[image omitted{alt ? `: ${alt}` : ''}]</span>,
          a: ({ href, children }) => (
            <a href={href} target="_blank" rel="noopener noreferrer">
              {children}
              <Icon name="external" />
            </a>
          ),
        }}
      >
        {text}
      </Markdown>
    </div>
  );
});
export function Tokens({ row }: { row: SessionRow }) {
  if (!row.tokens) return <span>unknown token usage</span>;
  const { in: input, cached, out } = row.tokens;

  const lower = row.usage_incomplete === true ? ' · incomplete (lower bound)' : '';
  return (
    <span title={`Input: ${exact(input)}; cached: ${exact(cached)}; output: ${exact(out)}`}>
      <Num value={input} /> input ({share(cached, input)} cached) / <Num value={out} /> output{lower}
    </span>
  );
}
function IssueDetail({ issue }: { issue: Overview['issues'][number] }) {
  const [open, setOpen] = useState(false);
  const [evidence, setEvidence] = useState<string>();
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    setEvidence(undefined);
    void api
      .session(issue.session, 0, controller.signal)
      .then((session) => {
        if (!controller.signal.aborted)
          setEvidence(issueEvidence(session.activity, issue.kind) ?? 'No matching command detail recorded.');
      })
      .catch(() => {
        if (!controller.signal.aborted) setEvidence('Could not load command detail. Close and reopen to retry.');
      });
    return () => controller.abort();
  }, [open, issue.session, issue.kind]);
  return (
    <Disclosure
      className={`min-w-0 flex-1 ${styles.meta}`}
      title={<span title={issue.text}>{reasonLabel(issue.kind)}</span>}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      {open && <pre className="max-h-[200px] text-ink">{evidence ?? 'Loading command detail…'}</pre>}
    </Disclosure>
  );
}
export function Issues({ issues, rows = [] }: { issues: Overview['issues']; rows?: SessionRow[] }) {
  const [expanded, setExpanded] = useState(false);
  const groups = groupIssues(issues, rows);
  return (
    <section className="min-w-0 border-t pt-3" aria-label="Issues">
      <h2 className="text-[20px]/7">Attention</h2>
      {issues.length ? (
        <>
          <ul className="m-0 list-none divide-y divide-line p-0">
            {(expanded ? groups : groups.slice(0, 5)).map(({ session, row, reasons }) => (
              <li key={session} className="flex min-w-0 flex-wrap items-baseline gap-x-3 gap-y-1 py-2 compact:py-1">
                {session ? (
                  <a className="text-base font-medium no-underline wrap-anywhere" href={`#/session/${session}`}>
                    {row ? sessionTitle(row) : 'Worker details'}
                  </a>
                ) : (
                  <strong>Codex limits</strong>
                )}
                {row && <span className="sr-only">{live(row) ? 'Current worker' : 'Historical session'}</span>}
                <div className="grid min-w-0 flex-1 basis-[220px] gap-1">
                  {reasons.map((issue, i) => (
                    /* biome-ignore lint/suspicious/noArrayIndexKey: These existing positional keys preserve mounted row identity. */
                    <div className="flex items-baseline gap-1" key={`${issue.kind}:${i}`}>
                      <span className="text-warning " title={issue.kind}>
                        <Icon name={issueIcon(issue.kind)} label={issue.kind} />
                      </span>
                      {['denied', 'crashed', 'failing'].includes(issue.kind) && session ? (
                        <IssueDetail issue={issue} />
                      ) : (
                        <span className={styles.meta} title={issue.text}>
                          {reasonLabel(issue.kind)}
                        </span>
                      )}
                    </div>
                  ))}
                </div>
              </li>
            ))}
          </ul>
          {groups.length > 5 && (
            /* biome-ignore lint/a11y/useButtonType: This control is outside a form; retain the existing markup. */
            <button className="mt-3 text-xs" aria-expanded={expanded} onClick={() => setExpanded((value) => !value)}>
              {expanded ? 'Show less' : `+${groups.length - 5} more`}
            </button>
          )}
        </>
      ) : (
        <p className={styles.meta}>No issues have been recorded.</p>
      )}
    </section>
  );
}

export function QuotaLimits({
  quota,
  now,
  heading = 'Codex limits',
}: {
  quota: Overview['quota'];
  now: number;
  heading?: string;
}) {
  const entries = Object.entries(quota ?? {}).filter(([, reading]) => reading.windows.length);
  return (
    <section className="min-w-0 flex-1 text-xs tabular [.spend-top_&]:min-w-[240px]" aria-label={heading}>
      <h2 className="font-sans text-[11px] font-semibold uppercase [letter-spacing:.1em] text-dim">{heading}</h2>
      <p className="mt-1! text-[11px] text-dim">observed limit use, not cost</p>
      {entries.length ? (
        entries.map(([name, reading]) => (
          <div key={name}>
            <p className="mt-2 text-dim">
              {Number.isFinite(reading.at) ? (
                <>
                  observed <TimeAgo at={reading.at} now={now} />
                </>
              ) : (
                'observation age unknown'
              )}
            </p>
            {reading.windows.map((window) => {
              const known =
                typeof window.used === 'number' &&
                Number.isFinite(window.used) &&
                window.used >= 0 &&
                window.used <= 100;
              const hasAge = typeof reading.at === 'number' && Number.isFinite(reading.at);
              const reset = window.resets_at;
              const hasReset = reset != null && Number.isFinite(reset);
              // An old observation or a passed reset cannot establish current headroom.
              const stale = hasAge && (now - reading.at >= 300 || (hasReset && reset <= now));
              const status = !known || !hasAge ? 'unknown' : stale ? 'stale' : window.used >= 80 ? 'low' : 'available';
              return (
                /* biome-ignore lint/a11y/useSemanticElements: Keep the explicit role and existing layout. */
                <div
                  role="group"
                  aria-label={`${window.label} quota ${status}`}
                  className={
                    'mt-2 text-xs ' +
                    (status === 'available'
                      ? 'text-success [&_p]:text-ink'
                      : status === 'low'
                        ? 'border-l-2 border-warning pl-2.5 text-warning'
                        : 'border-l-2 border-dashed border-dim pl-2.5 text-dim')
                  }
                  key={window.label}
                >
                  <p title={`${window.used}% used`}>
                    {window.label} ·{' '}
                    {known ? (
                      <>
                        <strong>{percentage(100 - window.used)} remaining</strong>
                        {' · '}
                        {percentage(window.used)} used
                      </>
                    ) : (
                      'remaining unknown'
                    )}
                  </p>
                  {known && <Meter label={`${name} ${window.label} used`} value={window.used} />}
                  {status === 'stale' || status === 'unknown' ? (
                    <small>{status === 'stale' ? 'Stale' : 'Unknown freshness or usage'}</small>
                  ) : null}
                  <small>
                    {hasReset ? (
                      <time dateTime={new Date(reset * 1000).toISOString()} title={exactTime(reset)}>
                        {reset > now ? `resets in ${duration(reset - now)}` : 'Reset time passed; awaiting observation'}
                      </time>
                    ) : (
                      'Reset time unknown'
                    )}
                  </small>
                </div>
              );
            })}
          </div>
        ))
      ) : (
        <Empty>Limit data is unavailable.</Empty>
      )}
    </section>
  );
}
export function Metrics({ data, now }: { data: Overview; now: number }) {
  const models = [
    ...new Map(
      data.rows.map((row) => [
        `${row.harness}:${row.actual_model || row.model}`,
        { model: row.actual_model || row.model, harness: row.harness },
      ]),
    ).values(),
  ];
  for (const speed of data.speed) {
    if (!models.some((m) => m.model === speed.model && m.harness === speed.harness)) models.push(speed);
  }
  const sampled = data.speed.filter(
    (speed) =>
      speed.tokens_per_s != null && Number.isFinite(speed.tokens_per_s) && speed.tokens_per_s >= 0 && speed.turns > 0,
  );
  const missing = models.filter(
    (model) => !sampled.some((speed) => speed.model === model.model && speed.harness === model.harness),
  );
  return (
    <section
      className="grid min-w-0 gap-4 border-t pt-3 compact:gap-3 md:grid-cols-2 lg:grid-cols-1"
      aria-label="Limits and real-work speed"
    >
      <QuotaLimits quota={data.quota} now={now} />
      <section className="grid min-w-0 content-start gap-2 text-xs tabular" aria-label="Measured speed">
        <h2 className="font-sans text-[11px] font-semibold uppercase [letter-spacing:.1em] text-dim">Measured speed</h2>
        {sampled.map((speed) => (
          <div
            key={`${speed.harness}:${speed.model}`}
            className="grid grid-cols-[minmax(0,1fr)_auto] gap-x-2 wrap-anywhere"
            title={`${speed.model} · ${speed.harness}: ${speed.tokens_per_s} tokens/s`}
          >
            <span className="text-dim">
              <Icon name="model" />
              {modelDisplay(speed.model, speed.harness)}
            </span>
            <strong className="text-sm font-medium">{speedLabel(speed.tokens_per_s)} median</strong>
            <small className="col-span-2">
              {plural(speed.turns, 'turn')} · last {plural(speed.window_days, 'day')}
            </small>
          </div>
        ))}
        {!sampled.length && <p className={styles.meta}>No measured speed yet.</p>}
        {!!missing.length && (
          <details className={styles.meta}>
            <summary>{plural(missing.length, 'model')} without speed samples</summary>
            {missing.map((model) => (
              <p key={`${model.harness}:${model.model}`}>
                <span title={`${model.harness} / ${model.model}`}>{modelDisplay(model.model, model.harness)}</span> · no
                data
              </p>
            ))}
          </details>
        )}
      </section>
    </section>
  );
}
interface TreeProps {
  rows: SessionRow[];
  parents?: SessionRow[];
  now: number;
  opened: string[];
  selected?: string;
  compact?: boolean;
  active?: boolean;
}
function SessionLink({ row, now, opened, selected, compact }: Omit<TreeProps, 'rows'> & { row: SessionRow }) {
  const seconds = end(row, now) - start(row);
  const tokens =
    row.tokens && (row.tokens.in != null || row.tokens.out != null)
      ? (row.tokens.in ?? 0) + (row.tokens.out ?? 0)
      : null;
  const partial = row.usage_incomplete || row.tokens?.in == null || row.tokens?.out == null;
  return (
    <a
      className={
        '@container block rounded-lg px-2 py-2 no-underline wrap-anywhere compact:py-1 ' +
        'hover:bg-muted focus-visible:outline-offset-[-3px] aria-[current=page]:bg-canvas ' +
        'border-l-2 border-transparent aria-[current=page]:border-primary'
      }
      href={`#/session/${row.session_id}`}
      aria-current={selected === row.session_id ? 'page' : undefined}
    >
      <Row
        title={
          <>
            {troubled(row) && !opened.includes(row.session_id) && (
              <span
                className="mr-1 inline-block size-[7px] rounded-full bg-warning"
                role="img"
                aria-label="Unopened problem"
                title="Unopened problem"
              />
            )}
            {sessionTitle(row)}
          </>
        }
        meta={
          compact ? (
            <StatusPill row={row} />
          ) : (
            <span
              title={`${row.harness} / ${row.actual_model || row.model}; ${roleLabel(row.role)}; ${row.effort} effort`}
            >
              {modelLabel(row)}
            </span>
          )
        }
        trailing={
          <>
            <span
              className={`col-start-2 row-start-1 row-span-2 text-right ${styles.meta} tabular
          @min-[520px]:col-auto @min-[520px]:row-auto @min-[520px]:row-span-1`}
            >
              {/* biome-ignore lint/a11y/useAriaPropsSupportedByRole: Preserve existing accessible markup. */}
              <span aria-label="Elapsed" title={`${seconds} seconds`}>
                {duration(seconds)}
              </span>
              {!compact && (
                <span className="block" title="Last activity">
                  {live(row) ? (
                    quietLabel(row, now) || (
                      <>
                        activity {row.last_activity_at ? <TimeAgo at={row.last_activity_at} now={now} /> : 'unrecorded'}
                      </>
                    )
                  ) : (
                    <>
                      finished <TimeAgo at={row.ended_at ?? row.last_activity_at ?? row.created_at} now={now} />
                    </>
                  )}
                </span>
              )}
            </span>
            {!compact && (
              <span
                className={
                  'col-span-2 flex flex-wrap items-center gap-x-3 text-xs tabular ' +
                  '@min-[520px]:col-span-1 @min-[520px]:max-w-[140px]'
                }
              >
                <StatusPill row={row} />
                <span
                  title={
                    row.tokens
                      ? `Input: ${exact(row.tokens.in)}; cached: ${exact(row.tokens.cached)}; output: ${exact(row.tokens.out)}`
                      : 'unknown token usage'
                  }
                >
                  {tokens != null ? (
                    <>
                      {partial && <abbr title="Incomplete usage; lower bound">≥</abbr>}
                      <Num value={tokens} /> tokens
                    </>
                  ) : (
                    'unknown token usage'
                  )}
                </span>
                {row.commands.failed > 0 && (
                  <span className="text-warning">
                    {row.commands.failed} failed / {row.commands.total}
                  </span>
                )}
              </span>
            )}
          </>
        }
      />
    </a>
  );
}
export function SessionTree({ rows, parents = rows, active = true, ...props }: TreeProps) {
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  if (!active) return null;
  const sorted = [...rows].sort(
    (a, b) =>
      Number(live(b)) - Number(live(a)) || b.created_at - a.created_at || a.session_id.localeCompare(b.session_id),
  );
  const byId = new Map(rows.map((row) => [row.session_id, row]));
  const parentById = new Map(parents.map((row) => [row.session_id, row]));
  const childrenById = new Map<string, SessionRow[]>();
  for (const row of sorted)
    if (row.parent_id) {
      childrenById.set(row.parent_id, [...(childrenById.get(row.parent_id) ?? []), row]);
    }
  const roots = sorted.filter((row) => !row.parent_id || !byId.has(row.parent_id));
  const groups = new Map<string, SessionRow[]>();
  for (const row of roots)
    groups.set(row.owner_label || 'Unknown owner', [...(groups.get(row.owner_label || 'Unknown owner') ?? []), row]);
  const descendants = (roots: SessionRow[], seen = new Set<string>()): SessionRow[] =>
    roots.flatMap((row) => {
      if (seen.has(row.session_id)) return [];
      seen.add(row.session_id);
      return [row, ...descendants(childrenById.get(row.session_id) ?? [], seen)];
    });
  const render = (row: SessionRow, ancestors: Set<string>): React.ReactNode => (
    <li key={row.session_id}>
      <SessionLink row={row} {...props} />
      {row.parent_id && !byId.has(row.parent_id) && (
        <small className="px-2" title={row.parent_id}>
          Started by {sessionTitle(parentById.get(row.parent_id) ?? { title: 'another worker' })}
        </small>
      )}
      {!ancestors.has(row.session_id) && childrenById.has(row.session_id) && (
        <ul
          aria-label={`Children of ${sessionTitle(row)}`}
          className="list-none border-l pl-3 [&_ul]:pl-0 md:[&_ul]:pl-3"
        >
          {childrenById.get(row.session_id)!.map((child) => render(child, new Set([...ancestors, row.session_id])))}
        </ul>
      )}
    </li>
  );
  return (
    <div className="[&_ul]:my-0 [&_li]:list-none [&_li+li]:border-t [&_li+li]:border-line">
      {[...groups]
        .sort(([a], [b]) => a.localeCompare(b))
        .map(([owner, children]) => {
          const workers = descendants(children);
          return (
            <details
              aria-label={`Started by ${ownerLabel(owner)}`}
              className="mb-2"
              key={owner}
              open={expanded[owner] ?? true}
              onToggle={(event) => {
                const value = event.currentTarget.open;
                setExpanded((previous) =>
                  (previous[owner] ?? true) === value ? previous : { ...previous, [owner]: value },
                );
              }}
            >
              <summary className={`px-2 py-1 ${styles.meta} wrap-anywhere`} title={owner}>
                Started by {ownerLabel(owner)} <span className="text-dim">({workers.length})</span>
                {!props.compact && (
                  <>
                    {!!workers.filter(live).length && <span> · {workers.filter(live).length} running</span>}
                    {!!workers.filter(troubled).length && (
                      <span> · {workers.filter(troubled).length} with problems</span>
                    )}
                  </>
                )}
              </summary>
              {(expanded[owner] ?? true) && (
                <ul className="list-none p-0">{children.map((row) => render(row, new Set()))}</ul>
              )}
            </details>
          );
        })}
    </div>
  );
}
export function History({ rows, omitted = 0, ...props }: TreeProps & { omitted?: number }) {
  const [query, setQuery] = useState('');
  const [open, setOpen] = useState(false);
  const history = rows.filter((row) => !live(row));
  const matches = !open
    ? []
    : history.filter((row) =>
        `${row.title} ${row.owner_label} ${row.session_id}`.toLowerCase().includes(query.toLowerCase()),
      );
  return (
    <details className="mb-2 border-t pt-3 lg:col-span-2" onToggle={(event) => setOpen(event.currentTarget.open)}>
      <summary className="px-3 py-2 text-sm">
        History · 30 days <span className="text-dim">({history.length})</span>
      </summary>
      {omitted > 0 && <p className="px-3 py-1 text-sm text-dim">{plural(omitted, 'older session')} not shown</p>}
      <label className={`block px-3 py-2 ${styles.meta}`}>
        Search history
        <input
          className="mt-1 block w-full p-2 text-sm"
          type="search"
          placeholder="Title, owner, or session ID"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
        />
      </label>
      <SessionTree rows={open ? matches : []} parents={rows} active={open} {...props} />
      {open && !matches.length && (
        <Empty>{history.length ? 'No sessions match your search.' : 'No history in the last 30 days.'}</Empty>
      )}
    </details>
  );
}
export const CommandCard = memo(function CommandCard({
  item,
  offset,
  sessionId,
  selected = false,
  now,
}: {
  item: Activity;
  offset: number;
  sessionId?: string;
  selected?: boolean;
  now?: number;
}) {
  const [open, setOpen] = useState(failed(item));
  const [touched, setTouched] = useState(false);
  // biome-ignore lint/correctness/useExhaustiveDependencies: Preserve the existing effect trigger and cleanup schedule.
  useEffect(() => {
    if (failed(item) && !touched) setOpen(true);
  }, [item.reason, item.x, item.s, touched]);
  const seconds = item.d != null ? item.d / 1000 : item.s === 'running' && now != null ? now - item.at : null;
  const label = item.s === 'running' ? 'Working' : reasonLabel(item.reason);
  return (
    <details
      id={`activity-${activityKey(item)}`}
      className={`command mb-3 scroll-m-6 overflow-hidden rounded-lg border bg-card text-sm ${
        failed(item) ? 'border-destructive' : ''
      } ${selected ? 'outline-2 outline-primary outline-offset-2' : ''}`}
      open={open}
      aria-label={item.t}
      data-selected={selected || undefined}
      onToggle={(e) => {
        const value = e.currentTarget.open;
        if (value !== open) {
          setTouched(true);
          setOpen(value);
        }
      }}
    >
      <summary className="flex items-center gap-2 p-3 compact:py-2 focus-visible:-outline-offset-3">
        <Icon name={commandIcon(item)} />
        <code className="min-w-0 flex-1 bg-transparent p-0 wrap-anywhere">{item.t}</code>
        {/* biome-ignore lint/a11y/useAriaPropsSupportedByRole: Preserve existing accessible markup. */}
        <span title={label} aria-label={label} className={failed(item) ? 'text-destructive' : 'text-dim'}>
          {item.s === 'running' ? 'Working' : failed(item) ? 'Failed' : item.x === 0 ? '✓' : '—'}
        </span>
        <span className="shrink-0 tabular text-dim" title={seconds != null ? `${seconds} seconds` : undefined}>
          {seconds != null ? duration(seconds, 'under a second') : 'unknown duration'}
        </span>
      </summary>
      <div className={`flex flex-wrap items-center gap-x-3 gap-y-2 border-t p-3 ${styles.meta}`}>
        <span title={`${item.at - offset} seconds`}>After {duration(item.at - offset, '0 sec')}</span>
        <span>
          {item.x == null ? 'exit unknown' : `exit ${item.x}`}
          {benign(item) ? ' (neutral)' : ''}
        </span>
        <span>{item.o === undefined ? 'size unrecorded' : plural(item.o.length, 'recorded character')}</span>
        <CopyButton text={item.t} label="Copy command" icon="shell" />
        <CopyButton text={item.o ?? ''} label="Copy output" icon="read" />
        {sessionId && (
          <CopyButton
            text={`${location.href.split('#')[0]}#/session/${sessionId}?cmd=${item.n}`}
            label="Copy link"
            icon="external"
          />
        )}
      </div>
      <p className={`px-3 pb-2 ${styles.meta}`}>{label}</p>
      <RecordedOutput output={item.o} />
      {item.cut && (
        <p className="px-4 py-2 text-xs text-warning">Only the last 1,500 recorded characters are available.</p>
      )}
    </details>
  );
});
function Axis({ from, to, elapsed = false }: { from: number; to: number; elapsed?: boolean }) {
  return (
    <div className="mb-2 flex justify-between text-[10px]/4 tabular text-dim">
      {[0, 0.25, 0.5, 0.75, 1].map((t) => (
        <span
          key={t}
          className={t === 0.25 || t === 0.75 ? 'hidden md:inline' : undefined}
          title={elapsed ? `${(to - from) * t} seconds` : exactTime(from + (to - from) * t)}
          style={!elapsed && t === 1 ? { visibility: 'hidden' } : undefined}
        >
          {elapsed ? duration((to - from) * t) : clockTime(from + (to - from) * t)}
        </span>
      ))}
    </div>
  );
}
export function Timeline({
  row,
  activity = [],
  from,
  to,
  detail = false,
  onCommand,
}: {
  row: SessionRow;
  activity?: Activity[];
  from: number;
  to: number;
  detail?: boolean;
  onCommand?: (item: Activity) => void;
}) {
  const svg = useRef<SVGSVGElement>(null);
  const [viewport, setViewport] = useState(1000);
  useEffect(() => {
    const element = svg.current;
    if (!element) return;
    const measure = () => {
      const width = element.getBoundingClientRect().width;
      if (width > 0) setViewport(width);
    };
    measure();
    if (typeof ResizeObserver === 'undefined') return;
    const observer = new ResizeObserver(measure);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);
  const rowFrom = Math.max(from, start(row)),
    rowTo = Math.min(to, end(row, to));
  if (rowTo < from || rowFrom > to) return <p className={`text-dim ${styles.meta}`}>Outside this range</p>;
  const scale = viewport / 100;
  const span = box({ start: rowFrom, end: rowTo }, from, to);
  const layout = barLayout(span.left * scale, span.width * scale, viewport, stateLabel(row));
  const commands = detail ? commandIntervals(activity, rowFrom, rowTo) : [];
  const last = row.last_activity_at;
  const tail =
    last != null && ((row.ended_at != null && last < row.ended_at) || (live(row) && to - last >= 120))
      ? [{ start: Math.max(rowFrom, last), end: rowTo }].filter((gap) => gap.end > gap.start)
      : [];
  const unknown = detail ? gaps(commands, rowFrom, rowTo) : tail;
  const description =
    `${stateLabel(row)} · start ${new Date(start(row) * 1000).toISOString()}` +
    ` · end ${new Date(end(row, to) * 1000).toISOString()} · duration ${duration(end(row, to) - start(row))}` +
    ` (${end(row, to) - start(row)} seconds)`;
  const problems = row.state === 'done' && row.problems.length ? 'state-problems' : '';
  return (
    /* biome-ignore lint/a11y/useSemanticElements: Keep the explicit role and existing layout. */
    <svg
      ref={svg}
      className="timeline block h-[50px] w-full overflow-visible"
      viewBox={`0 0 ${viewport} 50`}
      preserveAspectRatio="none"
      role="group"
      aria-label={`${row.title}: ${description}`}
    >
      {[0, 0.25, 0.5, 0.75, 1].map((t) => (
        <line className="gridline" key={t} x1={t * viewport} x2={t * viewport} y1="0" y2="50" />
      ))}
      <rect
        aria-label={description}
        className={`span ${detail ? 'detail-span' : ''} state-${row.state} ${problems}`}
        x={layout.x}
        width={layout.width}
        y="13"
        height="24"
        rx="3"
      >
        <title>{description}</title>
      </rect>
      {unknown.map((gap, i) => {
        const b = box(gap, from, to);
        return (
          /* biome-ignore lint/suspicious/noArrayIndexKey: These existing positional keys preserve mounted row identity. */
          <rect key={i} fill="url(#hatch)" x={b.left * scale} width={b.width * scale} y="13" height="24">
            <title>unobserved · {duration(gap.end - gap.start)}</title>
          </rect>
        );
      })}
      {!detail && (
        <text
          className="span-label"
          data-placement={layout.placement}
          textAnchor={layout.anchor}
          x={layout.labelX}
          y="29"
        >
          {stateLabel(row)}
        </text>
      )}
      {live(row) && (
        <line className="live-edge" x1={layout.x + layout.width} x2={layout.x + layout.width} y1="12" y2="38" />
      )}
      {commands.map((command) => {
        const b = box(command, from, to);
        const width = Math.max(4, b.width * scale);
        return (
          <a
            key={activityKey(command.item)}
            href={`#activity-${activityKey(command.item)}`}
            aria-label={`Go to command: ${command.item.t}`}
            onClick={(event) => {
              event.preventDefault();
              onCommand?.(command.item);
            }}
          >
            <rect
              className={`command-block ${failed(command.item) ? 'failure-block' : ''}`}
              x={Math.max(0, Math.min(b.left * scale, viewport - width))}
              width={width}
              y="11"
              height="28"
            />
            <title>
              {command.item.t} · {duration(command.end - command.start)}
            </title>
          </a>
        );
      })}
      {detail &&
        steps(activity)
          .filter((i) => i.k === 'message' && i.at >= from && i.at <= to)
          .map((item) => (
            <line
              className="message-tick"
              key={activityKey(item)}
              x1={position(item.at, from, to) * scale}
              x2={position(item.at, from, to) * scale}
              y1="3"
              y2="46"
            >
              <title>Message · +{duration(item.at - start(row))}</title>
            </line>
          ))}
      {!detail && row.commands.failed > 0 && (
        <text
          className="failure-pin"
          x={Math.min(viewport - 12, position(row.last_activity_at ?? rowTo, from, to) * scale)}
          y="11"
        >
          ▼<title>{plural(row.commands.failed, 'failed command')}; exact times unavailable in overview</title>
        </text>
      )}
    </svg>
  );
}

export function TimelineDefinitions() {
  return (
    <svg className="absolute size-0 overflow-hidden" aria-hidden="true">
      <defs>
        <pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse">
          <path d="M-2 2L2 -2M0 8L8 0M6 10L10 6" stroke="currentColor" strokeWidth="1" />
        </pattern>
      </defs>
    </svg>
  );
}
export function Swimlanes({
  rows,
  now,
  session,
  onCommand,
}: {
  rows: SessionRow[];
  now: number;
  session?: Session;
  onCommand?: (item: Activity) => void;
}) {
  const [range, setRange] = useState(1800);
  const from = now - range;
  const visible = rows.filter((row) => live(row) || (row.ended_at ?? row.last_activity_at ?? 0) >= from);
  return (
    <section className="mb-6 min-w-0 lg:col-span-2 compact:mb-4" aria-label="Shared clock">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2>Shared clock</h2>
          <p className={styles.meta}>One wall clock · session spans and recorded evidence</p>
        </div>
        <Range
          label="Timeline range"
          value={range}
          onChange={setRange}
          options={[
            [1800, '30 min'],
            [7200, '2 hours'],
            [43200, '12 hours'],
          ]}
        />
      </div>
      <div className="md:pl-[196px]">
        <Axis from={from} to={now} />
      </div>
      <div className="relative border-r border-primary">
        <span className="absolute -top-6 right-1 text-[10px]/4 text-primary">now</span>
        {visible.map((row) => (
          <div
            className="grid items-center border-t py-2 compact:py-1 md:grid-cols-[180px_minmax(0,1fr)] md:gap-4"
            key={row.session_id}
          >
            <a className="text-xs font-medium wrap-anywhere" href={`#/session/${row.session_id}`}>
              {sessionTitle(row)}
              {session?.session_id === row.session_id && <small>{stateLabel(row)}</small>}
            </a>
            <Timeline
              row={row}
              from={from}
              to={now}
              activity={session?.session_id === row.session_id ? session.activity : []}
              detail={session?.session_id === row.session_id}
              onCommand={onCommand}
            />
          </div>
        ))}
      </div>
      {!visible.length && <p className="text-dim">No workers in this range.</p>}
      <p className={styles.legend}>
        <span className={styles.hatch} /> unobserved <span>▰ command (opened session only)</span> <span>│ message</span>{' '}
        <span className="text-destructive">▼ failure</span>
      </p>
      <p className={styles.meta}>
        Overview pins mark the last recorded activity, not exact failure times. Open a session for command detail.
      </p>
    </section>
  );
}
export function SessionStrip({
  session,
  now,
  onCommand,
}: {
  session: Session;
  now: number;
  onCommand: (item: Activity) => void;
}) {
  const from = start(session),
    to = Math.max(from, end(session, now));
  const summary = stripSummary(session.activity, from, to);
  return (
    <section aria-label="Session strip" className="session-strip mb-5 [&>h2]:mb-3 [&>p]:mt-2 compact:mb-4">
      <h2>Session strip</h2>
      <Axis from={from} to={to} elapsed />
      <Timeline row={session} activity={session.activity} from={from} to={to} detail onCommand={onCommand} />
      <p className={styles.meta}>
        {plural(summary.commands, 'command')},{' '}
        <span className={summary.failed ? 'bad' : ''}>{summary.failed} failed</span>,{' '}
        {plural(summary.messages, 'message')}; {percentage(summary.percent)} of {duration(to - from)} observed.{' '}
        <span className={styles.hatch} /> unobserved · ▰ command · │ message
      </p>
    </section>
  );
}
export function TurnChart({ session }: { session: Session }) {
  const speeds = turnSpeeds(session.turns);
  const max = Math.max(1, ...speeds.map((t) => t.speed));
  if (!session.turns.length) return null;
  return (
    <section className="my-4 [&_summary]:text-xs [&_summary]:text-dim">
      <h2>Turn speed</h2>
      <p className={styles.meta}>
        Output tokens/s · {plural(speeds.length, 'measured turn')} from {plural(session.turns.length, 'token event')}
        {' · '}first event has no speed{speeds.length < 5 ? ' · few turns' : ''}
      </p>
      {speeds.length ? (
        <>
          <svg
            className="mt-3 block h-[100px] w-full"
            viewBox="0 0 600 100"
            role="img"
            aria-label="Output tokens per second by turn"
          >
            <text className="chart-label" x="0" y="12">
              {speedLabel(max)}
            </text>
            <text className="chart-label" x="0" y="96">
              0
            </text>
            <line className="gridline" x1="40" x2="600" y1="80" y2="80" />
            {speeds.map((turn, i) => (
              <rect
                // biome-ignore lint/suspicious/noArrayIndexKey: These existing positional keys preserve mounted row identity.
                key={`${turn.at}:${i}`}
                className="turn-bar"
                x={40 + (i * 560) / speeds.length}
                y={80 - (turn.speed / max) * 60}
                width={Math.max(1, 560 / speeds.length - 4)}
                height={(turn.speed / max) * 60}
              >
                <title>
                  Turn {i + 2}: {turn.speed} tokens/s
                </title>
              </rect>
            ))}
          </svg>
          <Disclosure title="Turn values">
            <ol className="list-decimal pl-6 text-xs">
              {speeds.map((turn, i) => (
                /* biome-ignore lint/suspicious/noArrayIndexKey: These existing positional keys preserve mounted row identity. */
                <li key={i} title={`${turn.speed} tokens/s`}>
                  Turn {i + 2}: {speedLabel(turn.speed)}
                </li>
              ))}
            </ol>
          </Disclosure>
        </>
      ) : (
        <p className="text-dim">Two timestamped turns are needed to measure speed.</p>
      )}
    </section>
  );
}
