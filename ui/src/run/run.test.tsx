import { cleanup, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { demoSummary } from '../components/SiteNav';
import type { StepEvent } from '../types';
import { formatDuration, toToolCalls } from './RunLog';
import { normalizePlanMarkdown, ReviewNote } from './RunNotes';
import { countToolCalls } from './useAgentRun';

afterEach(cleanup);

function step(partial: Partial<StepEvent>): StepEvent {
  return {
    step_index: 1,
    phase: 'implement',
    tool: 'read_file',
    args: {},
    result: 'ok',
    tokens_in: 0,
    tokens_out: 0,
    duration_ms: 12,
    ...partial,
  };
}

describe('plan text', () => {
  it('drops a filler opening line and keeps the bullets', () => {
    const plan = 'Here is a 3-5 bullet implementation plan:\n\n- Fix `cart.ts`';
    expect(normalizePlanMarkdown(plan)).toBe('- Fix `cart.ts`');
  });
});

describe('tool calls', () => {
  const steps = [
    step({ step_index: 1, phase: 'plan', tool: 'read_file', args: { path: 'src/a.ts' } }),
    step({ step_index: 2, phase: 'plan', tool: 'plan', args: {} }),
    step({ step_index: 3, tool: 'search_code', args: { query: 'subtotal' } }),
    step({ step_index: 4, tool: 'write_file', args: { path: 'src/a.ts', content: 'x' } }),
    step({
      step_index: 5,
      tool: 'handoff',
      args: {},
      result: { reason: 'repeated unchanged reads after edit' },
    }),
    step({
      step_index: 6,
      phase: 'verify',
      tool: 'run_tests',
      result: { passed: false, output: 'FAIL' },
    }),
    step({ step_index: 7, phase: 'review', tool: 'review', result: { verdict: 'approve' } }),
  ];

  it('counts MCP calls only, not model answers or the handoff note', () => {
    expect(countToolCalls(steps)).toBe(4);
  });

  it('names what each call acted on and flags failures', () => {
    const calls = toToolCalls(steps);
    expect(calls.map((c) => c.name)).toEqual([
      'read_file',
      'search_code',
      'write_file',
      'handoff',
      'run_tests',
    ]);
    expect(calls[0].target).toBe('src/a.ts');
    expect(calls[1].target).toBe('"subtotal"');
    expect(calls[3].target).toBe('repeated unchanged reads after edit');
    expect(calls[3].duration).toBeUndefined();
    expect(calls[4].status).toBe('error');
    expect(calls[4].errorMessage).toBe('Tests failed');
    expect(calls[0].status).toBe('complete');
  });

  it('formats durations', () => {
    expect(formatDuration(999)).toBe('999 ms');
    expect(formatDuration(15380)).toBe('15.4 s');
  });
});

describe('ReviewNote', () => {
  it('shows unresolved objections', () => {
    render(<ReviewNote review={{ verdict: 'request_changes', comments: ['Handle zero'] }} />);
    expect(screen.getByText(/still wants changes/)).toBeTruthy();
    expect(screen.getByText('Handle zero')).toBeTruthy();
  });
});

describe('demoSummary', () => {
  const demo = {
    demo_mode: true,
    ip_remaining: 4,
    ip_limit: 5,
    global_remaining: 40,
    global_limit: 50,
    real_pr_enabled: false,
  };
  it('says the remaining runs plainly', () => {
    expect(demoSummary(demo, null)).toBe('4 of 5 demo runs left today');
  });
  it('adds a note only when capacity is limited', () => {
    expect(demoSummary(demo, { capacity: 'limited', providers: {} })).toBe(
      '4 of 5 demo runs left today, AI capacity limited',
    );
    expect(demoSummary(demo, { capacity: 'ok', providers: {} })).toBe(
      '4 of 5 demo runs left today',
    );
    expect(demoSummary(null, null)).toBe('');
  });
});
