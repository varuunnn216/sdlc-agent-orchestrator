import { useCallback, useEffect, useMemo, useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Code } from '@astryxdesign/core/Code';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Layout } from '@astryxdesign/core/Layout';
import { List, ListItem } from '@astryxdesign/core/List';
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl';
import { Spinner } from '@astryxdesign/core/Spinner';
import { Step, Stepper } from '@astryxdesign/core/Stepper';
import { Switch } from '@astryxdesign/core/Switch';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { apiUrl } from '../api';
import { RunPanel } from '../run/RunPanel';
import { useAgentRun } from '../run/useAgentRun';
import type { DemoStatus, WorkItem } from '../types';

const STEPS = ['Choose a bug', 'Read the ticket', 'Watch the agents', 'Approve'] as const;
type Difficulty = 'all' | 'easy' | 'medium' | 'hard';

interface FixBugPageProps {
  demoStatus: DemoStatus | null;
  onRunStarted?: () => void;
}

/** A ticket list, one row per work item, newest symptom under the title. */
export function TicketList({
  items,
  selectedId,
  onSelect,
  isCompact = false,
}: {
  items: WorkItem[];
  selectedId?: string;
  onSelect: (item: WorkItem) => void;
  /** Titles only, for a narrow panel. */
  isCompact?: boolean;
}) {
  return (
    <List hasDividers edge="flush" aria-label="Tickets">
      {items.map((item) => (
        <ListItem
          key={item.id}
          itemKey={item.id}
          isSelected={item.id === selectedId}
          onClick={() => onSelect(item)}
          align="first-line"
          startContent={<Code className="ticket-id">{item.id}</Code>}
          label={item.title}
          description={
            isCompact ? undefined : (
              <Text type="supporting" color="secondary">
                {item.actual || item.description}
              </Text>
            )
          }
          endContent={
            <HStack gap={2} vAlign="center">
              <span className="difficulty" data-level={item.difficulty} aria-hidden="true">
                <i />
                <i />
                <i />
              </span>
              <Text type="supporting" color="secondary">
                {item.difficulty}
              </Text>
            </HStack>
          }
        />
      ))}
    </List>
  );
}

function TicketDetail({ item }: { item: WorkItem }) {
  const blocks: { title: string; body: string | string[] | undefined }[] = [
    { title: 'What goes wrong', body: item.actual },
    { title: 'Steps to reproduce', body: item.steps_to_reproduce },
    { title: 'Acceptance criteria', body: item.acceptance_criteria },
    { title: 'Expected', body: item.expected },
  ];
  return (
    <VStack gap={5}>
      <VStack gap={2} hAlign="start">
        <Code className="ticket-id">{item.id}</Code>
        <Heading level={2} data-testid="review-ticket-title">
          {item.title}
        </Heading>
        <Text color="secondary">{item.description}</Text>
      </VStack>
      {blocks.map(({ title, body }) =>
        !body || (Array.isArray(body) && body.length === 0) ? null : (
          <VStack key={title} gap={2}>
            <Heading level={3}>{title}</Heading>
            {Array.isArray(body) ? (
              <List listStyle="decimal" density="compact">
                {body.map((line, i) => (
                  <ListItem key={i} label={<Text>{line}</Text>} />
                ))}
              </List>
            ) : (
              <Text>{body}</Text>
            )}
          </VStack>
        ),
      )}
    </VStack>
  );
}

export function FixBugPage({ demoStatus, onRunStarted }: FixBugPageProps) {
  const [searchParams, setSearchParams] = useSearchParams();
  const itemId = searchParams.get('item') ?? '';

  const [items, setItems] = useState<WorkItem[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [loadError, setLoadError] = useState('');
  const [showStories, setShowStories] = useState(false);
  const [difficulty, setDifficulty] = useState<Difficulty>('all');
  const [step, setStep] = useState(0);
  const [maxStep, setMaxStep] = useState(0);
  const [isDryRun, setIsDryRun] = useState(true);

  const { run, start, cancel, approve, reject, reset } = useAgentRun(onRunStarted);

  useEffect(() => {
    fetch(apiUrl('/api/work-items'))
      .then((res) => res.json())
      .then((data: WorkItem[]) => setItems(data))
      .catch((err) => setLoadError(`The tickets could not load: ${String(err)}`))
      .finally(() => setIsLoading(false));
  }, []);

  const selected = useMemo(() => items.find((i) => i.id === itemId) ?? null, [items, itemId]);

  const goTo = useCallback((next: number) => {
    setStep(next);
    setMaxStep((prev) => Math.max(prev, next));
  }, []);

  // A link with ?item=BUG-2 opens straight on that ticket.
  useEffect(() => {
    if (!selected) return;
    if (selected.type === 'story') setShowStories(true);
    setStep((prev) => (prev === 0 ? 1 : prev));
    setMaxStep((prev) => Math.max(prev, 1));
  }, [selected]);

  useEffect(() => {
    if (run.status === 'awaiting_approval') goTo(3);
  }, [run.status, goTo]);

  const visible = items.filter(
    (item) =>
      (showStories || item.type === 'bug') &&
      (difficulty === 'all' || item.difficulty === difficulty),
  );
  const isCapReached =
    demoStatus !== null && (demoStatus.ip_remaining <= 0 || demoStatus.global_remaining <= 0);
  const isRunning = run.status === 'running';

  const choose = (item: WorkItem) => {
    reset();
    setSearchParams({ item: item.id });
    setStep(1);
    setMaxStep(1);
  };

  const runAgents = () => {
    if (!selected || isCapReached) return;
    goTo(2);
    void start(selected.id, isDryRun);
  };

  const startOver = () => {
    reset();
    setSearchParams({});
    setStep(0);
    setMaxStep(0);
  };

  return (
    <Layout height="auto" contentWidth={960} padding={6}>
      <VStack gap={6} paddingInline={4} paddingBlockStart={4} paddingBlockEnd={10}>
        <VStack gap={2}>
          <Heading level={1} type="display-3">
            Fix a bug
          </Heading>
          <Text color="secondary">
            Pick a ticket from the sample shop, watch the agents work on it, then approve or reject
            their diff.
          </Text>
        </VStack>

        <Stepper
          activeStep={step}
          label="Fix a bug"
          onStepClick={(index) => {
            if (!isRunning && index <= maxStep) setStep(index);
          }}
        >
          {STEPS.map((label, index) => (
            <Step
              key={label}
              step={index}
              label={label}
              isDisabled={index > maxStep || isRunning}
            />
          ))}
        </Stepper>

        {step === 0 && (
          <VStack gap={4}>
            <HStack hAlign="between" vAlign="center" wrap="wrap" gap={4}>
              <Switch label="Include stories" value={showStories} onChange={setShowStories} />
              <SegmentedControl
                label="Difficulty"
                value={difficulty}
                onChange={(v) => setDifficulty(v as Difficulty)}
              >
                <SegmentedControlItem value="all" label="All" />
                <SegmentedControlItem value="easy" label="Easy" />
                <SegmentedControlItem value="medium" label="Medium" />
                <SegmentedControlItem value="hard" label="Hard" />
              </SegmentedControl>
            </HStack>
            {loadError && <Banner status="error" title={loadError} collapsible={false} />}
            {isLoading ? (
              <Spinner label="Loading tickets" />
            ) : (
              <TicketList items={visible} selectedId={selected?.id} onSelect={choose} />
            )}
          </VStack>
        )}

        {step === 1 && selected && (
          <VStack gap={6}>
            <TicketDetail item={selected} />
            <Switch
              label="Dry-run PR"
              description="Records the branch and PR details without pushing or opening a real pull request"
              value={isDryRun}
              onChange={setIsDryRun}
            />
            {isCapReached && (
              <Banner
                status="warning"
                title="Today's demo runs are used up"
                description={`Each visitor gets ${demoStatus?.ip_limit} runs a day and the demo ${demoStatus?.global_limit} in total. Try again tomorrow, or run it locally with your own API key.`}
                collapsible={false}
              />
            )}
            <HStack gap={3}>
              <Button label="Back" onClick={() => setStep(0)} />
              <Button
                label="Run the agents"
                variant="primary"
                isDisabled={isCapReached}
                onClick={runAgents}
              />
            </HStack>
          </VStack>
        )}

        {step >= 2 && (
          <VStack gap={6}>
            <RunPanel
              run={run}
              isDryRun={isDryRun}
              onCancel={() => {
                void cancel();
                setStep(1);
              }}
              onApprove={approve}
              onReject={reject}
              afterDecision={
                <HStack gap={2}>
                  {run.status === 'rejected' && <Button label="Run again" onClick={runAgents} />}
                  <Button label="Fix another bug" variant="primary" onClick={startOver} />
                </HStack>
              }
            />
            {['failed', 'budget_exceeded', 'cancelled'].includes(run.status) && (
              <HStack gap={3}>
                <Button label="Back to the ticket" onClick={() => setStep(1)} />
                <Button
                  label="Try again"
                  variant="primary"
                  isDisabled={isCapReached}
                  onClick={runAgents}
                />
              </HStack>
            )}
          </VStack>
        )}
      </VStack>
    </Layout>
  );
}

export default FixBugPage;
