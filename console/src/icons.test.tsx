import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import fixture from '../fixtures/session.json';
import { stateWord } from './humanize';
import { commandIcon, Icon, issueIcon, stateIcon } from './icons';
import type { Activity, Session } from './types';
import { StatusPill } from './ui/StatusPill';

it('names standalone icons and hides icons accompanied by text', () => {
  const { container } = render(
    <>
      <Icon name="copy" label="Copy evidence" />
      <Icon name="stop" />
    </>,
  );
  expect(screen.getByRole('img', { name: 'Copy evidence' })).toBeInTheDocument();
  expect(container.querySelectorAll('svg[aria-hidden="true"]')).toHaveLength(1);
});
it.each(['running', 'done', 'failed', 'stopped', 'interrupted', 'unknown', 'launching'] as const)(
  'retains the state word for %s',
  (state) => {
    const { container } = render(<StatusPill row={{ ...(fixture as Session), state, problems: [] }} />);
    expect(container.textContent).toBe(stateWord(state));
    expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
    expect(stateIcon(state)).toBe(state === 'launching' ? 'running' : state);
  },
);
it('uses conservative command hints and covers issue kinds', () => {
  for (const [t, name] of [
    ['apply_patch file', 'edit'],
    ['cat file', 'read'],
    ['rg text', 'search'],
    ['echo ok', 'shell'],
  ]) {
    expect(commandIcon({ t } as Activity)).toBe(name);
  }
  for (const kind of ['quiet', 'denied', 'failing', 'crashed', 'expensive', 'limit', 'spawns'] as const) {
    expect(issueIcon(kind)).toBeTruthy();
  }
});
