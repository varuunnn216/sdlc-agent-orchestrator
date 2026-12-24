import { Relay } from '@lucasmarkes/hairline/react';
import { Button } from '@astryxdesign/core/Button';
import { Code } from '@astryxdesign/core/Code';
import { useMediaQuery } from '@astryxdesign/core/hooks';
import { CodeDiff } from '@astryxdesign/core/CodeDiff';
import { Divider } from '@astryxdesign/core/Divider';
import { Grid } from '@astryxdesign/core/Grid';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Layout } from '@astryxdesign/core/Layout';
import { Link } from '@astryxdesign/core/Link';
import { Table } from '@astryxdesign/core/Table';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { REPO_URL } from '../components/SiteNav';

type Role = {
  agent: string;
  calls: string[];
  limit: string;
};

/** Each role's tool allowlist, as enforced in agent/workflow.py. */
const ROLES: Role[] = [
  { agent: 'Planner', calls: ['read_file', 'search_code'], limit: 'Read only' },
  {
    agent: 'Coder',
    calls: ['read_file', 'search_code', 'write_file'],
    limit: 'Cannot edit existing tests',
  },
  { agent: 'Tester', calls: ['run_tests'], limit: 'Plain code, no model' },
  { agent: 'Reviewer', calls: [], limit: 'Sees only the ticket and diff' },
  { agent: 'You', calls: [], limit: 'Approves before any commit' },
];

/** The tools the project's own MCP server exposes (mcp_server/server.py). */
const TOOLS = [
  'list_work_items',
  'get_work_item',
  'list_files',
  'read_file',
  'search_code',
  'write_file',
  'run_tests',
  'get_diff',
  'open_pr',
];

/** The three rules the server enforces whatever the caller asks. */
const RULES: { tool: string; rule: string }[] = [
  { tool: 'write_file', rule: 'Existing tests and test config stay read-only' },
  { tool: 'run_tests', rule: 'Runs Vitest with no secrets in its environment' },
  { tool: 'open_pr', rule: 'Dry run, unless the server itself allows real PRs' },
];

/** The diff from recorded run bug-1-98645c47, unedited. */
const BUG_1_PATCH = `diff --git a/src/utils/cart.ts b/src/utils/cart.ts
index 427641f..7d35830 100644
--- a/src/utils/cart.ts
+++ b/src/utils/cart.ts
@@ -54,7 +54,7 @@ export function removeFromCart(items: CartItem[], productId: string): CartItem[]

 export function calculateSubtotal(items: CartItem[]): number {
   return items.reduce(
-    (sum, item) => sum + item.product.price,
+    (sum, item) => sum + item.product.price * item.quantity,
     0
   );
 }
`;

function prefersReducedMotion(): boolean {
  try {
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  } catch {
    return true;
  }
}

function Hero() {
  return (
    <VStack as="section" aria-label="Introduction" paddingBlockStart={6} vAlign="center">
      <Grid columns={{ minWidth: 360, max: 2 }} gap={10} align="center">
        <VStack gap={5} hAlign="start">
          <Heading level={1} type="display-1" textWrap="balance">
            Agents fix tickets.
            <br />
            You approve the PR.
          </Heading>
          <Text type="large" weight="normal" color="secondary" textWrap="pretty">
            A planner, coder, tester and reviewer work through an MCP server.
          </Text>
          <HStack gap={3} wrap="wrap">
            <Button label="Watch a live run" variant="primary" size="lg" href="/fix" />
            <Button
              label="Read the code"
              size="lg"
              href={REPO_URL}
              target="_blank"
              rel="noreferrer"
            />
          </HStack>
        </VStack>
        <VStack className="hero-figure">
          <Relay
            play={!prefersReducedMotion()}
            intensity={0.5}
            theme="dark"
            aria-label="An orchestrator hub with four branches; the path to the branch under the pointer lights up hop by hop"
          />
        </VStack>
      </Grid>
    </VStack>
  );
}

function Workflow() {
  // On a phone the tool names need the width; the limits column returns on wider screens.
  const isNarrow = useMediaQuery('(max-width: 640px)');
  return (
    <VStack as="section" gap={5} id="how-it-works" paddingBlock={3}>
      <Divider />
      <VStack gap={2} maxWidth={640}>
        <Heading level={2} type="display-3">
          Four agents, one graph
        </Heading>
        <Text type="large" weight="normal" color="secondary" textWrap="pretty">
          Each role gets only the tools it needs.
        </Text>
      </VStack>
      <VStack className="roles-table">
        <Table<Role>
          data={ROLES}
          idKey="agent"
          verticalAlign="top"
          columns={[
            {
              key: 'agent',
              header: 'Role',
              width: { type: 'pixel', value: 140 },
              renderCell: (r) => <Text weight="medium">{r.agent}</Text>,
            },
            {
              key: 'calls',
              header: 'Can call',
              renderCell: (r) =>
                r.calls.length === 0 ? (
                  <Text color="secondary">No tools</Text>
                ) : (
                  <HStack gap={2} wrap="wrap">
                    {r.calls.map((c) => (
                      <Code key={c}>{c}</Code>
                    ))}
                  </HStack>
                ),
            },
            ...(isNarrow
              ? []
              : [
                  {
                    key: 'limit',
                    header: 'Held to',
                    renderCell: (r: Role) => <Text color="secondary">{r.limit}</Text>,
                  },
                ]),
          ]}
        />
      </VStack>
    </VStack>
  );
}

function McpServer() {
  return (
    <VStack as="section" gap={5} paddingBlock={3} aria-labelledby="mcp-heading">
      <Divider />
      <Grid columns={{ minWidth: 320, max: 2 }} gap={10}>
        <VStack gap={4}>
          <VStack gap={2}>
            <Heading level={2} type="display-3" id="mcp-heading">
              Its own MCP server
            </Heading>
            <Text type="large" weight="normal" color="secondary" textWrap="pretty">
              Every read, write and test run goes through it, inside a throwaway copy of the app.
            </Text>
          </VStack>
          <HStack gap={2} wrap="wrap">
            {TOOLS.map((name) => (
              <Code key={name}>{name}</Code>
            ))}
          </HStack>
        </VStack>
        <VStack gap={4}>
          {RULES.map(({ tool, rule }) => (
            <VStack key={tool} gap={1} hAlign="start">
              <Code>{tool}</Code>
              <Text textWrap="pretty">{rule}</Text>
            </VStack>
          ))}
        </VStack>
      </Grid>
    </VStack>
  );
}

function RecordedRun() {
  return (
    <VStack as="section" gap={5} paddingBlock={3}>
      <Divider />
      <VStack gap={2} maxWidth={640}>
        <Heading level={2} type="display-3">
          One recorded run
        </Heading>
        <Text type="large" weight="normal" color="secondary" textWrap="pretty">
          BUG-1, cart subtotal ignored quantity. The first attempt failed its tests on a stray
          brace; the second passed and the reviewer approved.
        </Text>
      </VStack>
      <CodeDiff source={{ patch: BUG_1_PATCH }} changeIndicator="bars" collapsible={false} />
    </VStack>
  );
}

function EvalResults() {
  if (!__EVAL_STATS__) return null;
  const stats = __EVAL_STATS__;
  const figures = [
    { label: 'Cases passed', value: `${Math.round(stats.successRate)}%` },
    { label: 'Tool calls per case', value: Math.round(stats.avgToolCalls) },
    { label: 'Seconds per case', value: Math.round(stats.avgTimeSec) },
    { label: 'Cases', value: stats.totalCases },
  ];
  return (
    <VStack as="section" gap={5} paddingBlock={3} data-testid="eval-stats-section">
      <Divider />
      <VStack gap={2}>
        <Heading level={2} type="display-3">
          Measured, not claimed
        </Heading>
        <Text type="large" weight="normal" color="secondary">
          From evals/results/latest.md, read when the site is built.
        </Text>
      </VStack>
      <HStack gap={10} wrap="wrap">
        {figures.map((f) => (
          <VStack key={f.label} gap={1}>
            <Text type="display-3" hasTabularNumbers>
              {f.value}
            </Text>
            <Text type="supporting" color="secondary">
              {f.label}
            </Text>
          </VStack>
        ))}
      </HStack>
    </VStack>
  );
}

function Footer() {
  return (
    <VStack as="footer" gap={6} paddingBlockStart={3} paddingBlockEnd={8}>
      <Divider />
      <HStack hAlign="between" vAlign="center" wrap="wrap" gap={4}>
        <VStack gap={1}>
          <Text weight="medium">Pick a bug and watch it get fixed</Text>
          <Text type="supporting" color="secondary">
            Built by Varun Singh with React, Astryx, FastAPI, LangGraph and Vitest
          </Text>
        </VStack>
        <HStack gap={4} vAlign="center">
          <Link href={REPO_URL} isExternalLink>
            Source on GitHub
          </Link>
          <Button label="Watch a live run" variant="primary" size="lg" href="/fix" />
        </HStack>
      </HStack>
    </VStack>
  );
}

export function LandingPage() {
  return (
    <Layout height="auto" contentWidth={1120} padding={6}>
      <VStack gap={8} paddingInline={4}>
        <Hero />
        <Workflow />
        <McpServer />
        <RecordedRun />
        <EvalResults />
        <Footer />
      </VStack>
    </Layout>
  );
}

export default LandingPage;
