import { expect, it } from 'vitest';
import css from './style.css?raw';
import watch from './WatchView.tsx?raw';

function luminance(hex: string) {
  if (hex.length === 4) hex = '#' + [...hex.slice(1)].map((char) => char + char).join('');
  const values = hex
    .slice(1)
    .match(/../g)!
    .map((value) => {
      const channel = parseInt(value, 16) / 255;
      return channel <= 0.04045 ? channel / 12.92 : ((channel + 0.055) / 1.055) ** 2.4;
    });
  return values[0]! * 0.2126 + values[1]! * 0.7152 + values[2]! * 0.0722;
}
function contrast(a: string, b: string) {
  const values = [luminance(a), luminance(b)].sort((a, b) => b - a);
  return (values[0]! + 0.05) / (values[1]! + 0.05);
}
it('keeps normal text and focus colours at AA contrast on all light and dark surfaces', () => {
  const themes = [...css.matchAll(/(?:^\s*:root|:root\[data-theme="?dark"?\])\s*\{([^}]+)\}/gm)]
    .map((match) =>
      Object.fromEntries(
        [...match[1]!.matchAll(/--([a-z]+):\s*(#(?:[a-f0-9]{6}|[a-f0-9]{3}));?/g)].map((m) => [m[1]!, m[2]!]),
      ),
    )
    .filter((theme) => theme.fg);
  expect(themes).toHaveLength(2);
  for (const theme of themes) {
    for (const text of ['fg', 'dim', 'accent', 'ok', 'warn', 'bad']) {
      for (const surface of ['bg', 'side', 'card']) {
        expect(contrast(theme[text]!, theme[surface]!), `${text} on ${surface}`).toBeGreaterThanOrEqual(4.5);
      }
    }
  }
});

function composite(foreground: string, background: string, opacity: number) {
  const channels = (hex: string) =>
    (hex.length === 4 ? [...hex.slice(1)].map((c) => c + c) : hex.slice(1).match(/../g)!).map((channel) =>
      parseInt(channel, 16),
    );
  const back = channels(background);
  return (
    '#' +
    channels(foreground)
      .map((channel, index) =>
        Math.round(channel * opacity + back[index]! * (1 - opacity))
          .toString(16)
          .padStart(2, '0'),
      )
      .join('')
  );
}
it('keeps composited Watch evidence and outcome text at AA contrast, including arrival animations', () => {
  const rules = [...css.matchAll(/([^{}]+)\{([^{}]+)\}/g)]
    .filter(([_, selector]) => /watch-/.test(selector!))
    .map(([_, __, body]) => body)
    .join(';');
  const opacities = [
    1,
    ...[...rules.matchAll(/(?:opacity:\s*|opacity\()([.\d]+)/g)].map((match) => Number(match[1]!)),
    ...[...watch.matchAll(/opacity-(\d+)/g)].map((match) => Number(match[1]!) / 100),
  ];
  const themes = [...css.matchAll(/(?:^\s*:root|:root\[data-theme="?dark"?\])\s*\{([^}]+)\}/gm)]
    .map((match) =>
      Object.fromEntries(
        [...match[1]!.matchAll(/--([a-z]+):\s*(#(?:[a-f0-9]{6}|[a-f0-9]{3}));?/g)].map((m) => [m[1]!, m[2]!]),
      ),
    )
    .filter((theme) => theme.fg);
  for (const theme of themes)
    for (const alpha of opacities) {
      for (const text of ['fg', 'dim', 'ok', 'warn', 'bad'])
        for (const surface of ['bg', 'card']) {
          expect(
            contrast(composite(theme[text]!, theme[surface]!, alpha), theme[surface]!),
            `Watch ${text} on ${surface} at ${alpha} opacity`,
          ).toBeGreaterThanOrEqual(4.5);
        }
    }
  expect(css).not.toMatch(/@keyframes watch-[^{]+\{[^@]*filter:opacity/);
});
