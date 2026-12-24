import Markdown from 'react-markdown';
import { Banner } from '@astryxdesign/core/Banner';
import { Code } from '@astryxdesign/core/Code';
import { List, ListItem } from '@astryxdesign/core/List';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import type { ErrorDetail, Review } from '../types';

/** Drops a filler opening line such as "Here is a 3-5 bullet implementation plan:". */
export function normalizePlanMarkdown(raw: string): string {
  return raw
    .trim()
    .replace(
      /^(?:here(?:'s| is)\s+(?:a|the|my)?\s*(?:\d+(?:\s*[-–]\s*\d+)?\s*(?:bullet|step|point)s?\s*)?(?:concise\s+)?(?:implementation\s+)?plan(?:\s+for\s+[^:\n]+)?\s*:?)\s*\n+/i,
      '',
    );
}

/** The planner's plan, rendered from its Markdown with Astryx text and code. */
export function PlanNote({ plan }: { plan: string }) {
  return (
    <VStack gap={2} data-testid="plan-note">
      <Text weight="medium">Plan</Text>
      <Markdown
        components={{
          p: ({ children }) => (
            <Text as="p" display="block">
              {children}
            </Text>
          ),
          code: ({ children }) => <Code>{children}</Code>,
          ul: ({ children }) => <List listStyle="disc">{children}</List>,
          ol: ({ children }) => <List listStyle="decimal">{children}</List>,
          li: ({ children }) => <ListItem label={<Text>{children}</Text>} />,
        }}
      >
        {normalizePlanMarkdown(plan)}
      </Markdown>
    </VStack>
  );
}

const VERDICTS: Record<
  Review['verdict'],
  { title: string; status: 'success' | 'warning' | 'info' }
> = {
  approve: { title: 'Reviewer agent approved the diff', status: 'success' },
  request_changes: { title: 'Reviewer agent still wants changes', status: 'warning' },
  unclear: { title: 'Reviewer agent gave no clear verdict', status: 'info' },
};

export function ReviewNote({ review }: { review: Review }) {
  const { title, status } = VERDICTS[review.verdict];
  return (
    <Banner status={status} title={title} collapsible={false}>
      {review.comments.length > 0 && (
        <List listStyle="disc" density="compact">
          {review.comments.map((comment, i) => (
            <ListItem key={i} label={<Text>{comment}</Text>} />
          ))}
        </List>
      )}
    </Banner>
  );
}

function retryText(seconds?: number | null): string {
  if (!seconds || seconds <= 0) return '';
  if (seconds < 60) return ` Try again in about ${seconds} s.`;
  const mins = Math.ceil(seconds / 60);
  return mins < 60
    ? ` Try again in about ${mins} min.`
    : ` Try again in about ${Math.ceil(mins / 60)} h.`;
}

/** A failed run, said plainly, with the provider details one click away. */
export function RunError({ message, detail }: { message: string; detail: ErrorDetail | null }) {
  if (!message && !detail) return null;
  const isQuota = detail?.kind === 'quota_exhausted';
  const title = isQuota
    ? `Today's free AI capacity is used up.${retryText(detail?.retry_after_s)}`
    : message || 'The run failed';
  return (
    <Banner
      status="error"
      title={title}
      collapsible={detail ? { defaultIsOpen: false } : false}
      data-testid="run-error"
    >
      {detail && (
        <Text type="supporting" color="secondary">
          Provider {detail.provider || 'none'}, error {detail.kind}, {detail.attempts ?? 0} attempts
        </Text>
      )}
    </Banner>
  );
}
