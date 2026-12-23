import type { Review } from '../types';
import './AgentTrack.css';

const AGENTS = [
  { node: 'planner', label: 'Planner' },
  { node: 'coder', label: 'Coder' },
  { node: 'tester', label: 'Tester' },
  { node: 'reviewer', label: 'Reviewer' },
] as const;

/** `visits` is every workflow node entered so far, in order; repeats are retries. */
export function AgentTrack({ visits, running }: { visits: string[]; running: boolean }) {
  const current = running ? visits[visits.length - 1] : undefined;
  return (
    <ol className="agent-track" aria-label="Agent workflow" data-testid="agent-track">
      {AGENTS.map(({ node, label }) => {
        const count = visits.filter((v) => v === node).length;
        const state = node === current ? 'active' : count > 0 ? 'visited' : 'waiting';
        return (
          <li
            key={node}
            className={`agent-track-item is-${state}`}
            aria-current={state === 'active' ? 'step' : undefined}
          >
            {label}
            {count > 1 && <span className="agent-track-count">run {count}</span>}
          </li>
        );
      })}
    </ol>
  );
}

const VERDICTS: Record<Review['verdict'], string> = {
  approve: 'Reviewer agent: approved',
  request_changes: 'Reviewer agent: still wants changes',
  unclear: 'Reviewer agent: no clear verdict',
};

export function ReviewNote({ review }: { review: Review }) {
  return (
    <div className={`review-note is-${review.verdict}`} data-testid="review-note">
      <strong>{VERDICTS[review.verdict]}</strong>
      {review.comments.length > 0 && (
        <ul>
          {review.comments.map((comment, i) => (
            <li key={i}>{comment}</li>
          ))}
        </ul>
      )}
    </div>
  );
}
