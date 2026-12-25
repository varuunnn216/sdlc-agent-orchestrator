import { Button } from '@astryxdesign/core/Button';
import { CodeDiff } from '@astryxdesign/core/CodeDiff';
import { Divider } from '@astryxdesign/core/Divider';
import { Grid } from '@astryxdesign/core/Grid';
import { Heading } from '@astryxdesign/core/Heading';
import { HStack } from '@astryxdesign/core/HStack';
import { Layout } from '@astryxdesign/core/Layout';
import { Link } from '@astryxdesign/core/Link';
import { Text } from '@astryxdesign/core/Text';
import { VStack } from '@astryxdesign/core/VStack';
import { HeroRelay } from '../agents/HeroRelay';
import { ROLES, type RoleId } from '../agents/roles';
import { REPO_URL } from '../components/SiteNav';

type Access = 'model' | 'code';

/**
 * The nine tools in mcp_server/server.py and who reaches each one, as enforced in
 * agent/workflow.py: 'model' if the agent chooses to call it, 'code' if the workflow does.
 */
const TOOLS: { name: string; access: Partial<Record<RoleId, Access>> }[] = [
  { name: 'read_file', access: { planner: 'model', coder: 'model' } },
  { name: 'search_code', access: { planner: 'model', coder: 'model' } },
  { name: 'write_file', access: { coder: 'model' } },
  { name: 'get_work_item', access: { planner: 'code' } },
  { name: 'list_files', access: { planner: 'code', coder: 'code' } },
  { name: 'run_tests', access: { tester: 'code' } },
  { name: 'get_diff', access: { tester: 'code' } },
  { name: 'open_pr', access: { you: 'code' } },
];

const ACCESS_LABEL: Record<Access, string> = {
  model: 'the agent can call it',
  code: 'the workflow calls it',
};

/** The three rules the server enforces whatever the caller asks. */
const RULES: { tool: string; rule: string; role: RoleId }[] = [
  { tool: 'write_file', rule: 'Existing tests and test config stay read-only', role: 'coder' },
  { tool: 'run_tests', rule: 'Runs Vitest with no secrets in its environment', role: 'tester' },
  { tool: 'open_pr', rule: 'Dry run, unless the server itself allows real PRs', role: 'you' },
];

/** What happened in recorded run bug-1-98645c47, in order. */
const RECORDED: { role: RoleId; what: string }[] = [
  { role: 'planner', what: 'Wrote the plan' },
  { role: 'coder', what: 'First edit left a stray brace' },
  { role: 'tester', what: 'Tests failed, back to the coder' },
  { role: 'coder', what: 'Second edit' },
  { role: 'tester', what: 'Tests passed' },
  { role: 'reviewer', what: 'Approved the diff' },
];

/** The graph's two return paths and their limits (max_test_retries, max_review_retries). */
const RETURNS: Partial<Record<RoleId, string>> = {
  tester: 'Tests fail: back to the coder, up to twice',
  reviewer: 'Changes requested: back to the coder, once',
};

const labelOf = (id: RoleId) => ROLES.find((r) => r.id === id)?.label ?? id;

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

function SectionHead({ title, intro, id }: { title: string; intro: string; id?: string }) {
  return (
    <VStack gap={4} maxWidth={680} className="section-head">
      <Heading level={2} type="display-3" id={id}>
        {title}
      </Heading>
      <Text type="large" weight="normal" color="secondary" textWrap="pretty">
        {intro}
      </Text>
    </VStack>
  );
}

function Hero() {
  return (
    <VStack as="section" aria-label="Introduction" paddingBlock={6} vAlign="center">
      <Grid columns={{ minWidth: 340, max: 2 }} gap={10} align="center">
        <VStack gap={6} hAlign="start">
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
        <HeroRelay />
      </Grid>
    </VStack>
  );
}

function Workflow() {
  return (
    <VStack as="section" gap={6} id="how-it-works">
      <Divider />
      <SectionHead
        title="Four agents, one graph"
        intro="A ticket moves left to right. Failed work goes back to the coder, a limited number of times."
      />
      <VStack>
        <div className="loop loop-tests" aria-hidden="true" data-agent="tester">
          <span>{RETURNS.tester}</span>
        </div>
        <ol className="ribbon">
          {ROLES.map((r) => (
            <li key={r.id} data-agent={r.id}>
              <strong>{r.label}</strong>
              <span>{r.limit}</span>
              {RETURNS[r.id] && <span className="ribbon-return">{RETURNS[r.id]}</span>}
            </li>
          ))}
        </ol>
        <div className="loop loop-review" aria-hidden="true" data-agent="reviewer">
          <span>{RETURNS.reviewer}</span>
        </div>
      </VStack>
    </VStack>
  );
}

function McpServer() {
  return (
    <VStack as="section" gap={6} aria-labelledby="mcp-heading">
      <Divider />
      <Grid columns={{ minWidth: 340, max: 2 }} gap={10}>
        <VStack gap={8}>
          <SectionHead
            id="mcp-heading"
            title="Its own MCP server"
            intro="Agents reach the code only through it, inside a throwaway copy of the app. Each role gets only the tools it needs."
          />
          <ul className="rules">
            {RULES.map(({ tool, rule, role }) => (
              <li key={tool} data-agent={role}>
                <code>{tool}</code>
                <Text textWrap="pretty">{rule}</Text>
              </li>
            ))}
          </ul>
        </VStack>
        <VStack gap={4}>
          <table className="access">
            <thead>
              <tr>
                <th scope="col">Tool</th>
                {ROLES.map((r) => (
                  <th key={r.id} scope="col" data-agent={r.id}>
                    {r.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {TOOLS.map(({ name, access }) => (
                <tr key={name}>
                  <th scope="row">
                    <code>{name}</code>
                  </th>
                  {ROLES.map((r) => {
                    const how = access[r.id];
                    return (
                      <td key={r.id} data-agent={r.id}>
                        {how && (
                          <span
                            className="access-mark"
                            data-access={how}
                            role="img"
                            aria-label={ACCESS_LABEL[how]}
                          />
                        )}
                      </td>
                    );
                  })}
                </tr>
              ))}
              <tr>
                <th scope="row">
                  <code>list_work_items</code>
                </th>
                <td colSpan={ROLES.length} className="access-none">
                  Not used in a run, open to other MCP clients
                </td>
              </tr>
            </tbody>
          </table>
          <HStack gap={5} wrap="wrap" className="access-key" aria-hidden="true">
            <HStack gap={2} vAlign="center">
              <span className="access-mark" data-access="model" />
              <Text type="supporting" color="secondary">
                The agent can call it
              </Text>
            </HStack>
            <HStack gap={2} vAlign="center">
              <span className="access-mark" data-access="code" />
              <Text type="supporting" color="secondary">
                The workflow calls it
              </Text>
            </HStack>
          </HStack>
        </VStack>
      </Grid>
    </VStack>
  );
}

function RecordedRun() {
  return (
    <VStack as="section" gap={6}>
      <Divider />
      <SectionHead
        title="One recorded run"
        intro="BUG-1: the cart subtotal ignored quantity. The first attempt failed its tests, the second passed."
      />
      <div className="recorded">
        <ol className="timeline">
          {RECORDED.map(({ role, what }, i) => (
            <li key={i} data-agent={role}>
              <strong>{labelOf(role)}</strong>
              <Text color="secondary">{what}</Text>
            </li>
          ))}
        </ol>
        <CodeDiff source={{ patch: BUG_1_PATCH }} changeIndicator="bars" collapsible={false} />
      </div>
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
    <VStack as="section" gap={6} data-testid="eval-stats-section">
      <Divider />
      <SectionHead
        title="Eval results"
        intro="From evals/results/latest.md, read when the site is built."
      />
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
    <VStack as="footer" gap={8} paddingBlockEnd={8}>
      <div className="closing">
        <Heading level={2} type="display-3" textWrap="balance">
          Pick a bug and watch it get fixed
        </Heading>
        <Button label="Watch a live run" variant="primary" size="lg" href="/fix" />
      </div>
      <HStack hAlign="between" vAlign="center" wrap="wrap" gap={4}>
        <Text type="supporting" color="secondary">
          Built by{' '}
          <Link href="https://varun-singh-portfolio.vercel.app/" type="supporting">
            Varun Singh
          </Link>{' '}
          with React, Astryx, FastAPI, LangGraph and Vitest
        </Text>
        <Link href={REPO_URL} isExternalLink type="supporting">
          Source on GitHub
        </Link>
      </HStack>
    </VStack>
  );
}

export function LandingPage() {
  return (
    <Layout height="auto" contentWidth={1120} padding={6}>
      <VStack gap={10} paddingInline={4}>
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
