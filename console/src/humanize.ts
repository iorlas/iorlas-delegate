import type { SessionRow, Tokens } from './types';
type Locale = Intl.LocalesArgument;
export const number = (value: number | null, locale?: Locale, compact = true) => value == null || !Number.isFinite(value)
  ? 'unknown' : new Intl.NumberFormat(locale, {
    notation: compact ? 'compact' : 'standard', maximumFractionDigits: compact ? 1 : 20,
  }).format(value).replace(/K\b/g, 'k');
export const exact = (value: number | null | undefined, locale?: Locale) => value == null ? 'unknown' : number(value, locale, false);
export function tokenText(t: Tokens, f: (v: number | null) => string = number) {
  return `${t.in != null && t.cached != null ? `${f(t.in - t.cached)} fresh + ${f(t.cached)} cached` : f(t.in)} in / ${
    t.out != null && t.reasoning != null ? `${f(t.out - t.reasoning)} out + ${f(t.reasoning)} reasoning` : `${f(t.out)} out`}`;
}
export const plural = (count: number, singular: string, multiple = `${singular}s`, locale?: Locale) =>
  `${exact(count, locale)} ${count === 1 ? singular : multiple}`;
export function duration(seconds: number, zero = 'just started') {
  const value = Math.max(0, seconds);
  if (value === 0) return zero;
  if (value < 1) return 'under a second';
  if (Math.round(value) < 60) return plural(Math.round(value), 'sec');
  const minutes = Math.round(value / 60);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60), rest = minutes % 60;
  if (hours >= 24) return `${Math.floor(hours / 24)}d${hours % 24 ? ` ${hours % 24}h` : ''}`;
  return `${hours}h${rest ? ` ${rest}m` : ''}`;
}
export const exactTime = (at: number, locale?: Locale) => new Date(at * 1000).toLocaleString(locale);
export const clockTime = (at: number, locale?: Locale) =>
  new Date(at * 1000).toLocaleTimeString(locale, { hour: '2-digit', minute: '2-digit' });
export function age(at: number, now: number, locale?: Locale) {
  const seconds = Math.max(0, now - at), date = new Date(at * 1000), today = new Date(now * 1000);
  const day = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000;
  const days = day(today) - day(date);
  if (seconds < 60) return 'just now';
  if (days === 0) return seconds < 3600 ? `${Math.floor(seconds / 60)} min ago`
    : `${plural(Math.floor(seconds / 3600), 'hour', 'hours', locale)} ago`;
  if (days === 1) return `yesterday ${clockTime(at, locale)}`;
  if (days < 7) return date.toLocaleDateString(locale, { weekday: 'long' });
  return date.toLocaleDateString(locale, {
    month: 'short', day: 'numeric', ...(date.getFullYear() !== today.getFullYear() ? { year: 'numeric' as const } : {}),
  });
}
// Server day keys are calendar dates, never instants to convert across time zones.
export const calendarDate = (key: string, locale?: Locale) =>
  new Date(`${key}T12:00:00`).toLocaleDateString(locale, { month: 'short', day: 'numeric' });
export const percentage = (value: number | null, locale?: Locale) => value == null || !Number.isFinite(value) ? 'unknown'
  : value > 0 && value < 1 ? '<1%' : `${exact(Math.round(value), locale)}%`;
export const share = (part: number | null, total: number | null) =>
  percentage(part == null || total == null ? null : total > 0 ? Math.min(100, Math.max(0, part / total * 100)) : 0);
export const speedLabel = (value: number | null) => value == null ? 'unknown' : `${exact(Math.round(value))} tokens/s`;
const states: Record<SessionRow['state'], string> = {
  launching: 'Starting', queued: 'Queued', verifying: 'Verifying',
  running: 'Working', done: 'Finished', failed: 'Failed', stopped: 'Stopped',
  interrupted: 'Interrupted', unknown: 'Completion unknown',
};
export const stateWord = (state: SessionRow['state']) => states[state]!;
export const stateLabel = ({ state, problems, stuck }: Pick<SessionRow, 'state' | 'problems' | 'stuck'>) => state === 'running' && stuck
  ? 'Stuck' : state === 'done' && problems.length ? 'Finished with notes' : stateWord(state);
export const stateTone = (row: Pick<SessionRow, 'state' | 'problems'>) =>
  row.state === 'running' || row.state === 'launching' ? 'accent' : row.state === 'failed' ? 'bad'
    : row.state === 'done' && !row.problems.length ? 'ok' : row.state === 'stopped' ? 'dim' : 'warn';
export const sessionTitle = (row: Pick<SessionRow, 'title'>) => row.title || 'Untitled session';
export const name = (raw: string) => raw ? raw[0]!.toUpperCase() + raw.slice(1) : 'Unknown';
const models: Record<string, string> = {
  sol: 'GPT-6.1 Sol', luna: 'GPT-6 Luna', astra: 'GPT-6.3 Astra',
  sonnet: 'Claude Sonnet 5.5', haiku: 'Claude Haiku 5.5', opus: 'Claude Opus 5.5',
  fable: 'Fable', deepseek: 'DeepSeek', grok: 'Grok', glm: 'GLM', default: 'Default model',
};
export function modelName(raw: string): string {
  const key = raw.toLowerCase();
  if (Object.hasOwn(models, key)) return models[key]!;
  const gpt = /^gpt-(\d+(?:\.\d+)*)(?:-([a-z]+))?$/i.exec(raw);
  if (gpt) return `GPT-${gpt[1]!}${gpt[2]! ? ` ${name(gpt[2]!.toLowerCase())}` : ''}`;
  const claude = /^claude-(sonnet|haiku|opus)-(\d+)(?:[.-](\d+))?$/i.exec(raw);
  if (claude) return `Claude ${name(claude[1]!.toLowerCase())} ${claude[2]!}${claude[3]! ? `.${claude[3]!}` : ''}`;
  return raw;
}
export const modelDisplay = (model: string, harness: string) => `${modelName(model || 'default')} · ${name(harness)}`;
export const modelLabel = (row: Pick<SessionRow, 'model' | 'actual_model' | 'harness' | 'requested'>) =>
  modelDisplay(row.actual_model || row.model, row.harness)
  + (row.requested && row.requested.toLowerCase() !== (row.actual_model || row.model).toLowerCase()
    ? ` · asked ${/^[a-z]+$/i.test(row.requested) ? name(row.requested) : modelName(row.requested)}` : '');
export const groupLabel = (raw: string, by: string) => {
  const [harness, model] = raw.split(' / ');
  return by === 'model' ? modelDisplay(model ?? '', harness!) : by === 'role' ? roleLabel(raw) : ownerLabel(raw);
};
export const ownerLabel = (raw: string) => raw.replace(/\b[a-f0-9]{32}\b/gi, 'session').replace(/^unscoped$/, 'Unknown owner');
const roleLabel = (raw: string) => ({ scout: 'Research', build: 'Build', think: 'Review' })[raw]! ?? name(raw);
const reasons: Record<string, string> = {
  quiet: 'No activity has been recorded for a while.', denied: 'A command was blocked by its permission settings.',
  expensive: 'This worker used more input tokens than similar workers.', failing: 'Several commands did not succeed.',
  crashed: 'A worker process ended unexpectedly.', limit: 'An observed usage limit is nearly reached.',
  spawns: 'This owner started many workers in a short time.', ok: 'Finished successfully.', failed: 'The command did not succeed.',
  missing_tool: 'A required program was not found.', missing_file: 'A required file was not found.',
  network: 'A network request did not succeed.', no_match: 'No matches were found.', differs: 'Differences were found.',
  false: 'The condition was not met.', read_only: 'An action outside the read-only role was observed; commands may already have executed.',
  unclassified: 'The command could not be categorized.', unknown: 'No outcome was recorded.',
};
export function reasonLabel(raw: string | null | undefined): string {
  if (!raw) return reasons.unknown!;
  if (reasons[raw]!) return reasons[raw]!;
  if (/unclassified/i.test(raw)) return 'A command could not be categorized. Open Info for the recorded detail.';
  if (/sandbox denial|sandbox denied/i.test(raw)) return 'A command was blocked by its permission settings.';
  return raw;
}
