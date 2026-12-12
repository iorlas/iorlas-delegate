import { expect, it } from 'vitest';
import css from './style.css?raw';
import { defined } from './value';

function luminance(hex: string) {
  if (hex.length === 4) hex = `#${[...hex.slice(1)].map((char) => char + char).join('')}`;
  const values =
    hex
      .slice(1)
      .match(/../g)
      ?.map((value) => {
        const channel = parseInt(value, 16) / 255;
        return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
      }) ?? [];
  return defined(values[0]) * 0.2126 + defined(values[1]) * 0.7152 + defined(values[2]) * 0.0722;
}
function contrast(a: string, b: string) {
  const values = [luminance(a), luminance(b)].sort((a, b) => b - a);
  return (defined(values[0]) + 0.05) / (defined(values[1]) + 0.05);
}
it('keeps normal text and focus colours at AA contrast on all light and dark surfaces', () => {
  const themes = [...css.replace(/\s+/g, '').matchAll(/(?::root|:root\[data-theme="?dark"?\])\{([^}]+)\}/gm)]
    .map((match) =>
      Object.fromEntries(
        [...defined(match[1]).matchAll(/--([a-z]+):(#(?:[a-f0-9]{6}|[a-f0-9]{3}));?/g)].map((m) => [
          defined(m[1]),
          defined(m[2]),
        ]),
      ),
    )
    .filter((theme) => theme.fg);
  expect(themes).toHaveLength(2);
  for (const theme of themes) {
    for (const text of ['fg', 'dim', 'accent', 'ok', 'warn', 'bad']) {
      for (const surface of ['bg', 'side', 'card']) {
        expect(contrast(defined(theme[text]), defined(theme[surface])), `${text} on ${surface}`).toBeGreaterThanOrEqual(
          4.5,
        );
      }
    }
  }
});
