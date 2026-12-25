import type { ReactNode } from 'react';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Divider } from '@astryxdesign/core/Divider';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Link } from '@astryxdesign/core/Link';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { AgentFigure } from '../agents/AgentFigure';
import { ROLES, type RoleId } from '../agents/roles';
import { AgentTrack } from './AgentTrack';
import { DiffReview } from './DiffReview';
import { RunLog } from './RunLog';
import { PlanNote, ReviewNote, RunError } from './RunNotes';
import { countToolCalls, type AgentRun } from './useAgentRun';

function countFiles(diff: string): number {
  if (!diff) return 0;
  return (diff.match(/^diff --git /gm) ?? []).length || 1;
}

/** One figure in the run summary: the label above, the number set in tabular figures. */
function Figure({ label, value }: { label: string; value: ReactNode }) {
  return (
    <VStack gap={1}>
      <Text type="supporting" color="secondary">
        {label}
      </Text>
      <Text size="xl" weight="medium" hasTabularNumbers>
        {value}
      </Text>
    </VStack>
  );
}

/** Who has the ticket: the last agent entered, or the person once the agents have finished. */
function holderOf(run: AgentRun): RoleId {
  if (['awaiting_approval', 'approved', 'rejected'].includes(run.status)) return 'you';
  const last = [...run.visits].reverse().find((v) => ROLES.some((r) => r.id === v));
  return (last as RoleId | undefined) ?? 'planner';
}

interface RunPanelProps {
  run: AgentRun;
  isDryRun: boolean;
  onCancel: () => void;
  onApprove: () => Promise<void>;
  onReject: (reason: string) => Promise<void>;
  /** Shown after the person decides, e.g. "Fix another bug". */
  afterDecision?: ReactNode;
}

export function RunPanel({
  run,
  isDryRun,
  onCancel,
  onApprove,
  onReject,
  afterDecision,
}: RunPanelProps) {
  const isRunning = run.status === 'running';
  const holder = ROLES.find((r) => r.id === holderOf(run)) ?? ROLES[0];
  const isFinished = !isRunning && run.status !== 'idle';
  const toolCalls = countToolCalls(run.steps);
  const tests =
    run.testsPassed === true
      ? 'Passed'
      : run.testsPassed === false
        ? 'Failed'
        : isRunning
          ? 'Pending'
          : 'Not run';

  return (
    <VStack gap={6}>
      <div className="run-stage" data-agent={holder.id}>
        <AgentFigure role={holder.id} />
        <VStack gap={5}>
          <VStack gap={1}>
            <Heading level={2} type="display-3" className="run-holder">
              {holder.label}
            </Heading>
            <Text color="secondary">{holder.job}</Text>
          </VStack>
          <HStack hAlign="between" vAlign="center" wrap="wrap" gap={4}>
            <AgentTrack visits={run.visits} running={isRunning} />
            {isRunning && <Button label="Cancel run" variant="ghost" onClick={onCancel} />}
          </HStack>
          <HStack gap={8} wrap="wrap">
            <Figure label="Tool calls" value={toolCalls} />
            <Figure label="Time" value={`${run.elapsedSec} s`} />
            <Figure label="Tests" value={tests} />
            {isFinished && <Figure label="Files changed" value={countFiles(run.diff)} />}
          </HStack>
          {run.providerNote && (
            <Text type="supporting" color="secondary">
              {run.providerNote}
            </Text>
          )}
        </VStack>
      </div>
      <RunError message={run.error} detail={run.errorDetail} />

      {run.plan && <PlanNote plan={run.plan} />}

      <VStack gap={2}>
        <Heading level={3}>Tool calls</Heading>
        <RunLog steps={run.steps} isRunning={isRunning} />
      </VStack>

      {isFinished && (run.diff || run.review) && (
        <>
          <Divider />
          <VStack gap={4}>
            <Heading level={3}>Review the diff</Heading>
            {run.review && <ReviewNote review={run.review} />}
            <DiffReview
              diff={run.diff}
              canDecide={run.status === 'awaiting_approval'}
              isDryRun={isDryRun}
              onApprove={onApprove}
              onReject={onReject}
            />
          </VStack>
        </>
      )}

      {run.status === 'approved' && (
        <Banner
          status="success"
          title={
            run.prResult?.pr_url
              ? 'Approved, pull request opened'
              : 'Approved as a dry run, no PR opened'
          }
          collapsible={false}
          endContent={afterDecision}
        >
          {run.prResult?.pr_url ? (
            <Link href={run.prResult.pr_url} isExternalLink>
              {run.prResult.pr_url}
            </Link>
          ) : (
            <Text>Branch {run.prResult?.branch ?? 'dry-run'}</Text>
          )}
        </Banner>
      )}

      {run.status === 'rejected' && (
        <Banner
          status="info"
          title={`Rejected: ${run.rejectReason}`}
          collapsible={false}
          endContent={afterDecision}
        />
      )}
    </VStack>
  );
}
