import { useEffect, useState, type ReactNode } from 'react';
import { Banner } from '@astryxdesign/core/Banner';
import { Button } from '@astryxdesign/core/Button';
import { Code } from '@astryxdesign/core/Code';
import { useMediaQuery } from '@astryxdesign/core/hooks';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Layout, LayoutContent, LayoutPanel } from '@astryxdesign/core/Layout';
import { SegmentedControl, SegmentedControlItem } from '@astryxdesign/core/SegmentedControl';
import { Switch } from '@astryxdesign/core/Switch';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { apiUrl } from '../api';
import { RunPanel } from '../run/RunPanel';
import { useAgentRun } from '../run/useAgentRun';
import type { WorkItem } from '../types';
import { TicketList } from './FixBugPage';

type Filter = 'all' | 'bug' | 'story';

export function BacklogPage({ onRunStarted }: { onRunStarted?: () => void }) {
  const [items, setItems] = useState<WorkItem[]>([]);
  const [loadError, setLoadError] = useState('');
  const [filter, setFilter] = useState<Filter>('all');
  const [selectedId, setSelectedId] = useState('');
  const [isDryRun, setIsDryRun] = useState(true);
  const { run, start, cancel, approve, reject, reset } = useAgentRun(onRunStarted);

  useEffect(() => {
    fetch(apiUrl('/api/work-items'))
      .then((res) => res.json())
      .then((data: WorkItem[]) => {
        setItems(data);
        if (data.length > 0) setSelectedId(data[0].id);
      })
      .catch((err) => setLoadError(`The backlog could not load: ${String(err)}`));
  }, []);

  const visible = items.filter((item) => filter === 'all' || item.type === filter);
  const selected = items.find((i) => i.id === selectedId) ?? null;
  const isRunning = run.status === 'running';
  const isNarrow = useMediaQuery('(max-width: 720px)');

  const list: ReactNode = (
    <VStack gap={4} padding={4}>
      <HStack hAlign="between" vAlign="center">
        <Heading level={2}>Backlog</Heading>
        <Text type="supporting" color="secondary" hasTabularNumbers>
          {visible.length} tickets
        </Text>
      </HStack>
      <SegmentedControl
        label="Ticket type"
        layout="fill"
        value={filter}
        onChange={(v) => setFilter(v as Filter)}
      >
        <SegmentedControlItem value="all" label="All" />
        <SegmentedControlItem value="bug" label="Bugs" />
        <SegmentedControlItem value="story" label="Stories" />
      </SegmentedControl>
      <TicketList
        isCompact
        items={visible}
        selectedId={selectedId}
        onSelect={(item) => {
          if (isRunning) return;
          reset();
          setSelectedId(item.id);
        }}
      />
    </VStack>
  );

  const detail: ReactNode = (
    <VStack gap={6} padding={6} maxWidth={960}>
      {loadError && <Banner status="error" title={loadError} collapsible={false} />}
      {selected && (
        <VStack gap={4}>
          <VStack gap={2} hAlign="start">
            <Code className="ticket-id">{selected.id}</Code>
            <Heading level={1} type="display-3">
              {selected.title}
            </Heading>
            <Text color="secondary">{selected.description}</Text>
          </VStack>
          <HStack gap={4} vAlign="center" wrap="wrap">
            <Switch label="Dry-run PR" value={isDryRun} onChange={setIsDryRun} />
            <Button
              label={isRunning ? 'Running' : 'Run the agents'}
              variant="primary"
              isLoading={isRunning}
              onClick={() => void start(selected.id, isDryRun)}
            />
          </HStack>
        </VStack>
      )}
      {run.status === 'idle' && selected && (
        <Text color="secondary">Each MCP call the agents make shows up here as they make it</Text>
      )}
      {run.status !== 'idle' && (
        <RunPanel
          run={run}
          isDryRun={isDryRun}
          onCancel={() => void cancel()}
          onApprove={approve}
          onReject={reject}
        />
      )}
    </VStack>
  );

  if (isNarrow) {
    return (
      <VStack>
        {list}
        {detail}
      </VStack>
    );
  }

  return (
    <Layout
      height="auto"
      start={
        <LayoutPanel width={360} hasDivider>
          {list}
        </LayoutPanel>
      }
      content={<LayoutContent>{detail}</LayoutContent>}
    />
  );
}

export default BacklogPage;
