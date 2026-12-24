import { ChatToolCalls, type ChatToolCallItem } from '@astryxdesign/core/Chat';
import { CodeBlock } from '@astryxdesign/core/CodeBlock';
import { Text } from '@astryxdesign/core/Text';
import type { StepEvent } from '../types';
import { countToolCalls } from './useAgentRun';

export function formatDuration(ms: number): string {
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(1)} s`;
}

function failureOf(result: unknown): string | null {
  if (!result || typeof result !== 'object') return null;
  const record = result as Record<string, unknown>;
  if (record.error) return String(record.error);
  if (record.passed === false) return 'Tests failed';
  return null;
}

/** What a call acted on: a path, a search query, or the reason the coder handed off. */
function targetOf(step: StepEvent): string | undefined {
  const { args, result } = step;
  if (typeof args.path === 'string') return args.path;
  if (typeof args.query === 'string') return `"${args.query}"`;
  if (typeof args.branch === 'string') return args.branch;
  if (step.tool === 'handoff' && result && typeof result === 'object') {
    const reason = (result as Record<string, unknown>).reason;
    return typeof reason === 'string' ? reason : undefined;
  }
  return undefined;
}

function detailOf(step: StepEvent): string {
  const { content, ...rest } = step.args;
  const parts: string[] = [];
  if (Object.keys(rest).length > 0) parts.push(JSON.stringify(rest, null, 2));
  if (typeof content === 'string') parts.push(content);
  const output = step.result;
  if (step.tool === 'run_tests' && output && typeof output === 'object') {
    const text = (output as Record<string, unknown>).output;
    if (typeof text === 'string') parts.push(text.split('\n').slice(-12).join('\n'));
  }
  return parts.join('\n\n');
}

/** MCP calls (and the coder's handoff) as Astryx tool-call rows; model answers are left out. */
export function toToolCalls(steps: StepEvent[]): ChatToolCallItem[] {
  return steps
    .filter((s) => s.tool !== 'plan' && s.tool !== 'review')
    .map((step) => {
      const failure = failureOf(step.result);
      const detail = detailOf(step);
      return {
        key: String(step.step_index),
        name: step.tool,
        target: targetOf(step),
        node: step.phase,
        duration: step.tool === 'handoff' ? undefined : formatDuration(step.duration_ms),
        status: failure ? 'error' : 'complete',
        errorMessage: failure ?? undefined,
        resultDetail: detail ? (
          <CodeBlock
            code={detail}
            language="plaintext"
            maxHeight={280}
            isWrapped
            hasCopyButton={false}
          />
        ) : undefined,
      };
    });
}

export function RunLog({ steps, isRunning }: { steps: StepEvent[]; isRunning: boolean }) {
  const calls = toToolCalls(steps);
  if (calls.length === 0) {
    return (
      <Text color="secondary">
        {isRunning ? 'Starting the agents in an isolated copy of the app' : 'No tool calls yet'}
      </Text>
    );
  }
  const mcpCalls = countToolCalls(steps);
  return (
    <ChatToolCalls
      calls={calls}
      defaultIsExpanded
      label={`${mcpCalls} ${mcpCalls === 1 ? 'call' : 'calls'} through the MCP server`}
    />
  );
}
