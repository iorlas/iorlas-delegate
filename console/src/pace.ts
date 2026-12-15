import { duration } from './humanize';
export function pace(used: number, minutes: number, reset: number | null, at: number, now: number) {
  const left = Number.isFinite(used) && used >= 0 && used <= 100 ? 100 - used : null;
  const result = (state: string, projected: number | null = null, hours: number | null = null) => ({
    state, projected, hours, left, warning: ['watch', 'will-run-out', 'exhausted now'].includes(state),
    text: state === 'will-run-out' ? `runs out in ${duration(hours! * 3600, '0 min')}` : state,
  });
  if (left === null || reset === null || ![minutes, reset, at, now].every(Number.isFinite)
    || minutes <= 0 || reset <= now || at > now) return result('unknown');
  const window = minutes * 60, start = reset - window, elapsed = at - start;
  if (elapsed < 0) return result('unknown');
  if (now - at >= 300) return result('stale');
  if (used === 100) return result('exhausted now', null, 0);
  if (elapsed < Math.max(600, .05 * window)) return result('gathering pace');
  const projected = used / (elapsed / window);
  return result(projected < 80 ? 'healthy' : projected <= 100 ? 'watch' : 'will-run-out', projected,
    used === 0 ? null : Math.max(0, start + elapsed * 100 / used - now) / 3600);
}
