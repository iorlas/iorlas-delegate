export type Row = {
  machine?: string; read_only?: boolean;
  session_id: string; parent_id: string | null; host: string | null; owner_label: string; title: string; state: string
  commands?: { total: number; failed: number }
  stop_requested?: boolean; delivered?: boolean; attempts: number; reason: string; current_since?: number | null; stuck: boolean
  last_activity_at?: number | null; waiting_on?: 'model' | 'command' | 'tool' | null; current?: string | null
  alert: { level: 'good' | 'watch' | 'problem'; why: string | null }
  section: 'Needs you' | 'Working' | 'Since you left' | 'Earlier'; failed: boolean; issues: boolean
  harness: string | null; model: string | null; actual_model: string | null; requested: string | null
  created_at: number | null; started_at: number | null; ended_at: number | null; updated_at: number | null
  tokens: { in: number | null; cached: number | null; out: number | null;
    reasoning: number | null; fresh: number | null; new: number | null }
  cost_usd: number | null; cost_source: string; usage_incomplete: boolean | null; problems: string[]; verification_text: string
}
export type Limit = {
  name: string; used_pct: number; window_minutes: number; resets_at: number | null; source: string; at: number
  pace: 'healthy' | 'watch' | 'will-run-out' | 'unknown' | 'gathering pace' | 'exhausted now'
  projected_pct: number | null; fresh: boolean; age: number
}
export type Licence = {
  source: string; name: string; level: number; streak: number; stale: boolean; hollow: boolean
  text: string; detail: string; title: string
}
export type Verdict = { level: 'blind' | 'problem' | 'watch' | 'working' | 'clear'; headline: string;
  reasons: { text: string; session_id: string | null }[] }
export type Metrics = {
  runs: number; fresh: number; out: number; new: number; hit: number | null; median_fresh: number | null
  new_per_run: number; failure_pct?: number; commands_known: number
}
export type HarnessSpend = {
  harness: string; day: Metrics; week: Metrics; level: number; pair: string; detail: string[]
  models: { model: string; day: Metrics; week: Metrics; level: number }[]
  flags: { kind: string; harness: string; text: string; session_ids: string[] }[]
}
export type Spend = { day: Metrics; week: Metrics; new: number; hit: number | null; new_per_run: number
  level: number; pair: string; note: string; harnesses: HarnessSpend[] }
export type Activity = { start: number; end: number; lanes: { harness: string; session_ids: string[]; text: string }[] }
export type Tail = { id: string; at: number; kind: string; text: string; cut: boolean }
export type TextPage = { text: string; next: number | null }
export type Reader = { prompt: TextPage; answer: TextPage; items: Tail[]; earlier: number | null }
export type Snapshot = {
  machine_status?: string; type: 'snapshot'; now: number; rows: Row[]; limits: Limit[]; licences: Licence[];
  session_usage?: { context_percent?: number | null; context_color?: 'muted' | 'warning' | 'error'; cost_usd?: number | null };
  corrupt: unknown[];
  spend: Spend; activity: Activity; verdict: Verdict; blind: Verdict; expires_at: number }
export type Feed = { snapshot: Snapshot | null; error: boolean; tick: number }
export type View = {
  more: boolean; finished: number; timeline: number; selected: string | null; licence: string | null;
  reader: Reader | null; tailSession: string | null; promptOpen: boolean; answerOpen: boolean }
declare module 'claude-code' {
  interface PluginState { 'iorlas-delegate': { feed: Shaped<Feed>; view: Shaped<View>;
    'lab-pulse-speed': number; 'lab-hit-areas': boolean } }
}
