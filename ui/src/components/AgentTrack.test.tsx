import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { AgentTrack, ReviewNote } from './AgentTrack';

describe('AgentTrack', () => {
  it('marks the active agent and counts retries', () => {
    render(<AgentTrack visits={['planner', 'coder', 'tester', 'coder']} running />);
    const active = screen.getByText('Coder');
    expect(active.getAttribute('aria-current')).toBe('step');
    expect(screen.getByText('run 2')).toBeTruthy();
    expect(screen.getByText('Reviewer').className).toContain('is-waiting');
  });

  it('has no active agent once the run stops', () => {
    const { container } = render(<AgentTrack visits={['planner']} running={false} />);
    expect(container.querySelector('[aria-current]')).toBeNull();
  });
});

describe('ReviewNote', () => {
  it('shows unresolved objections', () => {
    render(<ReviewNote review={{ verdict: 'request_changes', comments: ['Handle zero'] }} />);
    expect(screen.getByText(/still wants changes/)).toBeTruthy();
    expect(screen.getByText('Handle zero')).toBeTruthy();
  });
});
