export type Row = {
  session_id: string; parent_id: string | null; host: string | null; owner_label: string; title: string; state: string
  attempts: number; current_since?: number | null; stuck: boolean; last_activity_at?: number | null; waiting_on?: 'model' | 'command' | 'tool' | null; current?: string | null
  section: 'ACTIVE' | 'NEEDS ATTENTION' | 'RECENT'; failed: boolean; issues: boolean
  harness: string | null; model: string | null; actual_model: string | null; requested: string | null
  created_at: number | null; started_at: number | null; ended_at: number | null; updated_at: number | null
  tokens: { in: number | null; cached: number | null; out: number | null; reasoning: number | null }
  cost_usd: number | null; cost_source: string; usage_incomplete: boolean | null; problems: string[]; verification_text: string
}
export type Snapshot = { type: 'snapshot'; now: number; rows: Row[]; corrupt: unknown[] }
export type Feed = { snapshot: Snapshot | null; error: boolean; tick: number }
export type View = { groups: Record<string, boolean>; older: Record<string, boolean>; selected: string | null; tab: 'Sessions' | 'Timeline' }
declare module 'claude-code' {
  interface PluginState { 'iorlas-delegate': { feed: Shaped<Feed>; view: Shaped<View>; tick: Shaped<number> } }
}
