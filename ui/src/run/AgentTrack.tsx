import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { VisuallyHidden } from '@astryxdesign/core/VisuallyHidden';

export const AGENTS = [
  { node: 'planner', label: 'Planner' },
  { node: 'coder', label: 'Coder' },
  { node: 'tester', label: 'Tester' },
  { node: 'reviewer', label: 'Reviewer' },
] as const;

type AgentState = 'active' | 'visited' | 'waiting';

const SAID: Record<AgentState, string> = {
  active: 'working now',
  visited: 'done',
  waiting: 'not started',
};

/** `visits` is every workflow node entered so far, in order; a repeat is a retry. */
export function AgentTrack({ visits, running }: { visits: string[]; running: boolean }) {
  const current = running ? visits[visits.length - 1] : undefined;
  return (
    <HStack as="ol" gap={2} wrap="wrap" className="agent-track" aria-label="Agent workflow">
      {AGENTS.map(({ node, label }) => {
        const count = visits.filter((v) => v === node).length;
        const state: AgentState = node === current ? 'active' : count > 0 ? 'visited' : 'waiting';
        return (
          <HStack
            as="li"
            key={node}
            gap={2}
            vAlign="center"
            data-agent={node}
            data-state={state}
            aria-current={state === 'active' ? 'step' : undefined}
          >
            <Text color="inherit" weight="medium">
              {label}
            </Text>
            <VisuallyHidden>{SAID[state]}</VisuallyHidden>
            {count > 1 && (
              <Text type="supporting" color="inherit" hasTabularNumbers>
                run {count}
              </Text>
            )}
          </HStack>
        );
      })}
    </HStack>
  );
}
