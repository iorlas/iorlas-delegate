export type Row = { session_id: string; title: string; state: string; harness: string | null; model: string | null; actual_model: string | null; created_at: number | null; ended_at: number | null; updated_at: number | null; problems: string[]; verification_text: string }
export type Snapshot = { type: 'snapshot'; now: number; rows: Row[]; corrupt: unknown[] }
export type Feed = { snapshot: Snapshot | null; error: boolean }
declare module 'claude-code' {
  interface PluginState { 'iorlas-delegate': { feed: Shaped<Feed> } }
}
