import { useEffect, useState } from 'react';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { AgentFigure } from './AgentFigure';
import { ROLES } from './roles';

const SECONDS_PER_ROLE = 4.5;

/** The hero figure. It passes the ticket along by itself until the visitor picks a role. */
export function HeroRelay() {
  const [index, setIndex] = useState(0);
  const [isPicked, setIsPicked] = useState(false);

  useEffect(() => {
    if (isPicked || window.matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const timer = window.setInterval(
      () => setIndex((i) => (i + 1) % ROLES.length),
      SECONDS_PER_ROLE * 1000,
    );
    return () => window.clearInterval(timer);
  }, [isPicked]);

  const role = ROLES[index];
  return (
    <VStack className="hero-relay" gap={3} hAlign="center">
      <AgentFigure role={role.id} />
      <div className="role-tabs" role="group" aria-label="Who has the ticket">
        {ROLES.map((r, i) => (
          <button
            key={r.id}
            type="button"
            data-agent={r.id}
            aria-pressed={i === index}
            onClick={() => {
              setIndex(i);
              setIsPicked(true);
            }}
          >
            {r.label}
          </button>
        ))}
      </div>
      <Text color="secondary" justify="center" textWrap="balance">
        {role.job}
      </Text>
    </VStack>
  );
}
