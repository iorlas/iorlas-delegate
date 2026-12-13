import { stateWord } from './humanize';
import { render, screen } from '@testing-library/react';
import { expect, it } from 'vitest';
import { Icon } from './icons';
import { StatusPill } from './ui/StatusPill';
import fixture from '../fixtures/session.json';
import type { Session } from './types';
it('names standalone icons and hides icons accompanied by text', () => {
  const { container } = render(<><Icon name="copy" label="Copy evidence"/><Icon name="stopped"/></>);
  expect(screen.getByRole('img', { name: 'Copy evidence' })).toBeInTheDocument();
  expect(container.querySelectorAll('svg[aria-hidden="true"]')).toHaveLength(1);
});
it.each(['running', 'done', 'failed', 'stopped', 'interrupted', 'unknown', 'launching'] as const)
('retains the state word for %s', state => {
  const { container } = render(<StatusPill row={{ ...fixture as Session, state, problems: [] }}/>);
  expect(container.textContent).toBe(stateWord(state));
  expect(container.querySelector('svg')).toHaveAttribute('aria-hidden', 'true');
  expect(container.querySelector('.icon')).toBeInTheDocument();
});
