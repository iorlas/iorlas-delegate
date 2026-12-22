// Pane render input exposes no current scheme or subtree override. Tokens follow the host;
// fixed preview surfaces deliberately pair their own background and text. SVG marks work on both.
export const tokens = { text: 'text', muted: 'subtle', dim: 'inactive', surface: 'surface-1',
  band: 'surface-2', border: 'border', success: 'success', warning: 'warning', error: 'error', accent: 'claude' } as const
export const palette = { success: '#508568', warning: '#a37c34', error: '#b96b75', inactive: '#7c8390',
  mix: ['#58879c', '#9274a7', '#a47c42', '#528a73', '#85818e'], accent: '#7c7fc0',
  label: '#7c7c7c', ink: '#101827', paper: '#f4f6fc' }
export const colors = [palette.success, palette.warning, palette.error, palette.inactive, palette.accent]
export const palettes = {
  light: { ...palette, surface: '#ffffff', band: '#eef0f4', text: '#263041', muted: '#536176',
    border: '#b5bdca', failure: '#f8e5e8', done: '#38694c', working: '#4e55a0', failed: '#a03648',
    stopped: '#626a77', attention: '#886015' },
  dark: { ...palette, surface: '#1a1a1a', band: '#292d36', text: '#e3e7ef', muted: '#a5afc0',
    border: '#626d80', failure: '#47252d', done: '#8fbd9d', working: '#a6a9ee', failed: '#ee9ba9',
    stopped: '#a1a8b4', attention: '#d6b26e' }
} as const
export type Scheme = keyof typeof palettes
export const statusColor = (state: string) => state === 'failed' || state === 'problem' ? palette.error :
  state === 'attention' || state === 'watch' ? palette.warning : state === 'done' || state === 'good' ? palette.success :
    state === 'working' ? palette.accent : palette.inactive
