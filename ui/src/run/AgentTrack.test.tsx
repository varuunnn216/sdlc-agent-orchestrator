import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { AgentTrack } from './AgentTrack';

afterEach(cleanup);

function itemFor(label: string): HTMLElement {
  return screen.getByText(label).closest('li') as HTMLElement;
}

describe('AgentTrack', () => {
  it('marks the active agent and counts retries', () => {
    render(<AgentTrack visits={['planner', 'coder', 'tester', 'coder']} running />);
    expect(itemFor('Coder').getAttribute('aria-current')).toBe('step');
    expect(itemFor('Coder').dataset.state).toBe('active');
    expect(screen.getByText('run 2')).toBeTruthy();
    expect(itemFor('Tester').dataset.state).toBe('visited');
    expect(itemFor('Reviewer').dataset.state).toBe('waiting');
  });

  it('has no active agent once the run stops', () => {
    const { container } = render(<AgentTrack visits={['planner']} running={false} />);
    expect(container.querySelector('[aria-current]')).toBeNull();
    expect(itemFor('Planner').dataset.state).toBe('visited');
  });
});
