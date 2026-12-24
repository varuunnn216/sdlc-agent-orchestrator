import { useLocation } from 'react-router-dom';
import { HStack } from '@astryxdesign/core/HStack';
import { Text } from '@astryxdesign/core/Text';
import { TopNav, TopNavHeading, TopNavItem } from '@astryxdesign/core/TopNav';
import { RouterLink } from './RouterLink';
import type { DemoStatus, LlmStatus } from '../types';

export const REPO_URL = 'https://github.com/varuunnn216/sdlc-agent-orchestrator';

interface SiteNavProps {
  demoStatus: DemoStatus | null;
  llmStatus: LlmStatus | null;
}

/** Remaining demo runs, said plainly; the provider note appears only when capacity is limited. */
export function demoSummary(demo: DemoStatus | null, llm: LlmStatus | null): string {
  if (!demo) return '';
  const runs = `${demo.ip_remaining} of ${demo.ip_limit} demo runs left today`;
  return llm?.capacity === 'limited' ? `${runs}, AI capacity limited` : runs;
}

export function SiteNav({ demoStatus, llmStatus }: SiteNavProps) {
  const { pathname } = useLocation();
  const summary = demoSummary(demoStatus, llmStatus);

  return (
    <TopNav
      heading={<TopNavHeading heading="SDLC Agent Orchestrator" headingHref="/" as={RouterLink} />}
      startContent={
        <>
          <TopNavItem
            label="Live run"
            href="/fix"
            as={RouterLink}
            isSelected={pathname === '/fix'}
          />
          <TopNavItem
            label="Backlog"
            href="/backlog"
            as={RouterLink}
            isSelected={pathname === '/backlog'}
          />
          <TopNavItem label="GitHub" href={REPO_URL} target="_blank" rel="noreferrer" />
        </>
      }
      endContent={
        summary ? (
          <HStack className="nav-demo-summary">
            <Text type="supporting" color="secondary" hasTabularNumbers>
              {summary}
            </Text>
          </HStack>
        ) : null
      }
    />
  );
}
