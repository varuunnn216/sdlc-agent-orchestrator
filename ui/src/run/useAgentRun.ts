import { useCallback, useEffect, useRef, useState } from 'react';
import { apiUrl } from '../api';
import type { ErrorDetail, PrResult, Review, StepEvent } from '../types';

export type RunStatus =
  | 'idle'
  | 'running'
  | 'awaiting_approval'
  | 'approved'
  | 'rejected'
  | 'failed'
  | 'cancelled'
  | 'budget_exceeded'
  | string;

export interface AgentRun {
  runId: string;
  status: RunStatus;
  plan: string;
  steps: StepEvent[];
  /** Workflow nodes entered so far, in order; a repeat is a retry. */
  visits: string[];
  review: Review | null;
  diff: string;
  testsPassed: boolean | null;
  error: string;
  errorDetail: ErrorDetail | null;
  providerNote: string;
  prResult: PrResult | null;
  rejectReason: string;
  elapsedSec: number;
}

const EMPTY: AgentRun = {
  runId: '',
  status: 'idle',
  plan: '',
  steps: [],
  visits: [],
  review: null,
  diff: '',
  testsPassed: null,
  error: '',
  errorDetail: null,
  providerNote: '',
  prResult: null,
  rejectReason: '',
  elapsedSec: 0,
};

/** 'plan' and 'review' steps are model answers and 'handoff' is a workflow note, not MCP calls. */
export function countToolCalls(steps: StepEvent[]): number {
  return steps.filter((s) => !['plan', 'review', 'handoff'].includes(s.tool)).length;
}

/**
 * One agent run: starts it, follows its event stream, and approves, rejects or cancels it.
 * `onSettled` fires when the run starts and when it ends, so callers can refresh demo quotas.
 */
export function useAgentRun(onSettled?: () => void) {
  const [run, setRun] = useState<AgentRun>(EMPTY);
  const sourceRef = useRef<EventSource | null>(null);
  const startedAtRef = useRef<number | null>(null);

  const patch = useCallback(
    (next: Partial<AgentRun>) => setRun((prev) => ({ ...prev, ...next })),
    [],
  );

  const elapsed = () =>
    startedAtRef.current === null
      ? 0
      : Math.max(0, Math.round((Date.now() - startedAtRef.current) / 1000));

  useEffect(() => () => sourceRef.current?.close(), []);

  useEffect(() => {
    if (run.status !== 'running') return;
    const timer = window.setInterval(() => patch({ elapsedSec: elapsed() }), 500);
    return () => window.clearInterval(timer);
  }, [run.status, patch]);

  const start = useCallback(
    async (itemId: string, dryRun: boolean) => {
      sourceRef.current?.close();
      startedAtRef.current = Date.now();
      setRun({ ...EMPTY, status: 'running' });

      try {
        const res = await fetch(apiUrl('/api/runs'), {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ item_id: itemId, dry_run: dryRun }),
        });
        const data = await res.json();
        if (!res.ok) throw new Error(data.detail ?? 'The run could not start');
        onSettled?.();
        patch({ runId: data.run_id });

        const source = new EventSource(apiUrl(`/api/runs/${data.run_id}/stream`));
        sourceRef.current = source;
        source.onmessage = (msg) => {
          const ev = JSON.parse(msg.data);
          if (ev.type === 'plan') {
            patch({ plan: ev.plan ?? '' });
          } else if (ev.type === 'node') {
            setRun((prev) => ({ ...prev, visits: [...prev.visits, ev.node] }));
          } else if (ev.type === 'review') {
            patch({ review: ev.review });
          } else if (ev.type === 'provider_switch') {
            patch({ providerNote: `Switched from ${ev.from} to ${ev.to}: ${ev.reason}` });
          } else if (ev.type === 'step') {
            setRun((prev) => ({ ...prev, steps: [...prev.steps, ev.step] }));
          } else if (ev.type === 'done') {
            patch({
              status: ev.status,
              diff: ev.diff ?? '',
              testsPassed: typeof ev.tests_passed === 'boolean' ? ev.tests_passed : null,
              error: ev.error ?? '',
              errorDetail: ev.error_detail ?? null,
              elapsedSec: Math.max(1, elapsed()),
            });
            onSettled?.();
            source.close();
          }
        };
        source.onerror = () => source.close();
      } catch (err) {
        patch({ status: 'failed', error: err instanceof Error ? err.message : String(err) });
      }
    },
    [onSettled, patch],
  );

  const cancel = useCallback(async () => {
    sourceRef.current?.close();
    if (run.runId) {
      try {
        await fetch(apiUrl(`/api/runs/${run.runId}/cancel`), { method: 'POST' });
      } catch {
        // The run stops server-side on its own if this request is lost.
      }
    }
    patch({ status: 'cancelled' });
  }, [run.runId, patch]);

  const approve = useCallback(async () => {
    if (!run.runId) return;
    const res = await fetch(apiUrl(`/api/runs/${run.runId}/approve`), { method: 'POST' });
    const data = await res.json();
    if (!res.ok) {
      patch({ error: data.detail ?? 'Approval failed' });
      return;
    }
    patch({ status: data.status, prResult: data.pr_result ?? null });
  }, [run.runId, patch]);

  const reject = useCallback(
    async (reason: string) => {
      if (!run.runId) return;
      const text = reason.trim() || 'Rejected by reviewer';
      const res = await fetch(apiUrl(`/api/runs/${run.runId}/reject`), {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ reason: text }),
      });
      const data = await res.json();
      if (!res.ok) {
        patch({ error: data.detail ?? 'Rejection failed' });
        return;
      }
      patch({ status: data.status, rejectReason: data.reject_reason ?? text });
    },
    [run.runId, patch],
  );

  const reset = useCallback(() => {
    sourceRef.current?.close();
    startedAtRef.current = null;
    setRun(EMPTY);
  }, []);

  return { run, start, cancel, approve, reject, reset };
}
