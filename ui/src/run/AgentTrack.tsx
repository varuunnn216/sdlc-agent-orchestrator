import { HStack } from '@astryxdesign/core/HStack';
import { StatusDot } from '@astryxdesign/core/StatusDot';
import { Text } from '@astryxdesign/core/Text';

export const AGENTS = [
  { node: 'planner', label: 'Planner' },
  { node: 'coder', label: 'Coder' },
  { node: 'tester', label: 'Tester' },
  { node: 'reviewer', label: 'Reviewer' },
] as const;

type AgentState = 'active' | 'visited' | 'waiting';

const DOT: Record<AgentState, 'warning' | 'success' | 'neutral'> = {
  active: 'warning',
  visited: 'success',
  waiting: 'neutral',
};

const SAID: Record<AgentState, string> = {
  active: 'working now',
  visited: 'done',
  waiting: 'not started',
};

/** `visits` is every workflow node entered so far, in order; a repeat is a retry. */
export function AgentTrack({ visits, running }: { visits: string[]; running: boolean }) {
  const current = running ? visits[visits.length - 1] : undefined;
  return (
    <HStack as="ol" gap={6} wrap="wrap" className="agent-track" aria-label="Agent workflow">
      {AGENTS.map(({ node, label }) => {
        const count = visits.filter((v) => v === node).length;
        const state: AgentState = node === current ? 'active' : count > 0 ? 'visited' : 'waiting';
        return (
          <HStack
            as="li"
            key={node}
            gap={2}
            vAlign="center"
            data-state={state}
            aria-current={state === 'active' ? 'step' : undefined}
          >
            <StatusDot
              variant={DOT[state]}
              label={`${label}: ${SAID[state]}`}
              isPulsing={state === 'active'}
            />
            <Text color={state === 'waiting' ? 'secondary' : 'primary'}>{label}</Text>
            {count > 1 && (
              <Text type="supporting" color="secondary" hasTabularNumbers>
                run {count}
              </Text>
            )}
          </HStack>
        );
      })}
    </HStack>
  );
}
