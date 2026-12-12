import { describe, expect, it } from 'vitest';
import {
  age,
  calendarDate,
  duration,
  exact,
  modelDisplay,
  modelLabel,
  modelName,
  number,
  ownerLabel,
  percentage,
  plural,
  reasonLabel,
  sessionTitle,
  share,
  speedLabel,
  stateLabel,
} from './humanize';

describe('readable measurements', () => {
  it.each([
    [0, 'just started'],
    [0.5, 'under a second'],
    [1, '1 sec'],
    [2, '2 secs'],
    [2154, '36 min'],
    [4320, '1h 12m'],
    [59.5, '1 min'],
    [3599, '1h'],
    [86399, '1d'],
  ])('formats %s seconds', (value, expected) => {
    expect(duration(value as number)).toBe(expected);
  });
  it('keeps locale separators, compact rounding, missing observations and tiny shares distinct', () => {
    expect(number(75700000, 'en-US')).toBe('75.7M');
    expect(number(1200, 'en-US')).toBe('1.2k');
    expect(number(340000, 'en-US')).toBe('340k');
    expect(exact(12345, 'de-DE')).toBe('12.345');
    expect(number(null)).toBe('unknown');
    expect(number(0)).toBe('0');
    expect(percentage(63.123)).toBe('63%');
    expect(percentage(0.01)).toBe('<1%');
    expect(percentage(0)).toBe('0%');
    expect(share(null, 100)).toBe('unknown');
    expect(share(0, 0)).toBe('0%');
    expect(speedLabel(34.2)).toBe('34 tokens/s');
  });
  it('handles zero, one and irregular plurals', () => {
    expect(plural(0, 'worker')).toBe('0 workers');
    expect(plural(1, 'worker')).toBe('1 worker');
    expect(plural(2, 'process', 'processes')).toBe('2 processes');
  });
});
describe('calendar-aware times', () => {
  const now = new Date(2026, 11, 12, 14, 7).getTime() / 1000;
  it('uses relative minutes and local calendar boundaries', () => {
    expect(age(now - 10, now)).toBe('just now');
    expect(age(now - 120, now)).toBe('2 min ago');
    expect(age(new Date(2026, 11, 11, 14, 5).getTime() / 1000, now, 'en-GB')).toBe('yesterday 14:05');
    expect(age(new Date(2026, 11, 10, 14).getTime() / 1000, now, 'en-US')).toBe('Thursday');
    expect(age(new Date(2026, 11, 1).getTime() / 1000, now, 'en-US')).toBe('Dec 1');
    expect(age(now + 60, now)).toBe('just now');
    expect(calendarDate('2026-03-08', 'en-US')).toBe('Mar 8');
  });
  it('uses the requested locale for day names and the preferred clock', () => {
    expect(age(new Date(2026, 11, 10, 14).getTime() / 1000, now, 'de-DE')).toBe('Donnerstag');
    expect(age(new Date(2026, 11, 11, 14, 5).getTime() / 1000, now, 'en-US')).toMatch(/2:05 PM/);
  });
});
it('names models, states, owners and reasons without exposing a session ID as the title', () => {
  expect(modelDisplay('gpt-6.1-sol', 'codex')).toBe('GPT-6.1 Sol · Codex');
  expect(modelLabel({ actual_model: 'gpt-6.1-sol', model: 'sol', harness: 'codex', requested: 'sol' })).toBe(
    'GPT-6.1 Sol · Codex · asked Sol',
  );
  expect(stateLabel({ state: 'done', problems: ['note'] })).toBe('Finished with notes');
  expect(stateLabel({ state: 'running', problems: [] })).toBe('Working');
  expect(reasonLabel('denied')).toBe('A command was blocked by its permission settings.');
  expect(reasonLabel('unclassified')).toBe('The command could not be categorized.');
  expect(sessionTitle({ title: '' })).toBe('Untitled session');
  expect(ownerLabel(`Owner ${'a'.repeat(32)}`)).toBe('Owner session');
});

it.each([
  ['gpt-6-astra', 'GPT-6 Astra'],
  ['gpt-6.3-astra', 'GPT-6.3 Astra'],
  ['gpt-6.1-terra', 'GPT-6.1 Terra'],
  ['gpt-6-luna', 'GPT-6 Luna'],
  ['gpt-6.1-sol', 'GPT-6.1 Sol'],
  ['GPT-6-ASTRA', 'GPT-6 Astra'],
  ['claude-sonnet-5-5', 'Claude Sonnet 5.5'],
  ['claude-haiku-5-5', 'Claude Haiku 5.5'],
  ['claude-opus-5-5', 'Claude Opus 5.5'],
  ['claude-sonnet-4.6', 'Claude Sonnet 4.6'],
  ['sonnet', 'Claude Sonnet 5.5'],
  ['custom_Model-v2', 'custom_Model-v2'],
  ['vendor/model-name', 'vendor/model-name'],
  ['constructor', 'constructor'],
  ['__proto__', '__proto__'],
])('formats model %s as %s', (raw, expected) => {
  expect(modelName(raw)).toBe(expected);
});
