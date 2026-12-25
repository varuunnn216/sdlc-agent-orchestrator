/** The four agents and the person who approves, in the order a ticket meets them. */
export const ROLES = [
  {
    id: 'planner',
    label: 'Planner',
    job: 'Reads the ticket and the code, then writes a plan.',
    limit: 'Read only',
  },
  {
    id: 'coder',
    label: 'Coder',
    job: 'Edits the code. Existing tests are locked.',
    limit: 'Cannot edit existing tests',
  },
  {
    id: 'tester',
    label: 'Tester',
    job: 'Runs Vitest and reads the exit code. No model involved.',
    limit: 'Plain code, no model',
  },
  {
    id: 'reviewer',
    label: 'Reviewer',
    job: 'Judges the change from the ticket and the diff alone.',
    limit: 'Sees only ticket and diff',
  },
  {
    id: 'you',
    label: 'You',
    job: 'Approve or reject. Nothing is committed before that.',
    limit: 'Approves before any commit',
  },
] as const;

export type RoleId = (typeof ROLES)[number]['id'];

/** The theme token that carries each role's colour; app.css maps the same ones to data-agent. */
export const ROLE_COLOUR: Record<RoleId, string> = {
  planner: '--color-data-categorical-blue',
  coder: '--color-data-categorical-purple',
  tester: '--color-data-categorical-orange',
  reviewer: '--color-data-categorical-pink',
  you: '--color-data-categorical-green',
};
