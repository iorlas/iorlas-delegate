type State = 'launching' | 'running' | 'queued' | 'verifying' | 'done' | 'failed' | 'stopped' | 'interrupted' | 'unknown';
export interface Tokens { in: number | null; cached: number | null; out: number | null; reasoning?: number | null }
export interface SessionRow {
  machine?: string; read_only?: boolean;
  session_id: string; parent_id: string | null; owner: string | null; owner_label: string; title: string;
  state: State; delivered: boolean; host: string; harness: string; model: string; actual_model: string | null;
  launcher_name?: string | null; harness_version?: string; sandbox?: string;
  harness_update?: { installed: string | null; latest: string | null; pinned: string | null;
    behind: boolean; upgrade: string | null } | null;
  requested: string | null; effort: string; role: string; created_at: number;
  started_at: number | null; ended_at: number | null; stop_requested: boolean;
  last_activity_at: number | null; usage_incomplete?: boolean | null; tokens: Tokens | null;
  commands: { total: number; failed: number }; problems: string[]; stuck: boolean; answered: boolean;
}
interface QuotaWindow { window_minutes: number; name: string; used: number; resets_at: number | null }
type Quota = Record<string, { windows: QuotaWindow[]; at: number; reached: string | null }> | null;
interface Speed { model: string; harness: string; tokens_per_s: number | null; turns: number; window_days: number }
export interface Issue { session: string; kind: 'quiet'|'failing'|'denied'|'crashed'|'expensive'|'limit'|'spawns'; text: string }
export interface Overview {
  machine_status?: string;
  now: number; root: string; quota: Quota; rows: SessionRow[]; issues: Issue[];
  history_truncated: boolean; history_omitted: number;
}
type Reason = 'ok'|'failed'|'denied'|'crashed'|'missing_tool'|'missing_file'|'network'|'no_match'|'differs'|'false';
export interface Activity {
  n: number; k: 'message'|'command'; s: 'running'|'finished'; t: string;
  at: number; d?: number; x?: number | null; id?: string; o?: string; cut?: boolean; reason?: Reason; w?: number;
}
export interface Turn extends Tokens { at: number; model: string; duration: number | null; usage_incomplete: boolean }
export interface Session extends SessionRow {
  lane_name?: string | null; route?: string | null;
  host_session_id: string | null; attempts?: Attempt[]; brief: string; answer: string; activity: Activity[]; next: number; capped: boolean;
  transcript: { path: string | null; unavailable: string | null }; session_dir: string; turns: Turn[];
}
export interface StopReport { survivors: number[]; uncertain: boolean }
interface Attempt {
  harness: string; sandbox?: string; model: string; state: State; reason: string | null;
  tokens: Tokens; usage_incomplete?: boolean | null;
}
interface ReportedTokens extends Tokens { usage_incomplete?: boolean | null }
export interface SpendRow extends ReportedTokens {
  parent_id: string; day: string; role: string; model: string; harness: string; owner_label: string;
  sessions: number; unknown_sessions: number;
}
export interface SpendData {
  lanes: LaneSpend[]; lanes_error: string | null;
  speed: Speed[]; calendar_days: string[]; period_start: number; now: number; days: number; rows: SpendRow[];
  totals: ReportedTokens & { sessions: number; unknown_sessions: number; top_session_tokens: number[] };
}
export interface LaneSpend {
  name: string; kind: 'subscription' | 'api_key'; spent_usd: number | null; reserve_usd: number; budget_usd: number | null;
  sessions: number; unknown_costs: number; exhausted_until: number | null;
  transitions: { route: string; reason: 'spent_usd' | 'window_exhausted' | 'credit_exhausted'; count: number }[];
}
