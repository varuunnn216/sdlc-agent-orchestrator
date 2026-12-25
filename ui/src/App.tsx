import { lazy, Suspense, useCallback, useEffect, useState } from 'react';
import { Navigate, Route, Routes } from 'react-router-dom';
import { AppShell } from '@astryxdesign/core/AppShell';
import { LinkProvider } from '@astryxdesign/core/Link';
import { Spinner } from '@astryxdesign/core/Spinner';
import { Theme } from '@astryxdesign/core/theme';
import { VStack } from '@astryxdesign/core/VStack';
import { apiUrl } from './api';
import { themes, defaultThemeSlug } from './astryx-themes';
import { Backdrop } from './components/Backdrop';
import { RouterLink } from './components/RouterLink';
import { SiteNav, type ColourMode } from './components/SiteNav';
import type { DemoStatus, LlmStatus } from './types';

const LandingPage = lazy(() => import('./pages/LandingPage'));
const FixBugPage = lazy(() => import('./pages/FixBugPage'));
const BacklogPage = lazy(() => import('./pages/BacklogPage'));

/** The visitor's saved choice, or dark. */
function savedMode(): ColourMode {
  try {
    return localStorage.getItem('theme') === 'light' ? 'light' : 'dark';
  } catch {
    return 'dark';
  }
}

export function App() {
  const [mode, setMode] = useState<ColourMode>(savedMode);
  const [demoStatus, setDemoStatus] = useState<DemoStatus | null>(null);
  const [llmStatus, setLlmStatus] = useState<LlmStatus | null>(null);

  const chooseMode = (next: ColourMode) => {
    setMode(next);
    try {
      localStorage.setItem('theme', next);
    } catch {
      // Private browsing can refuse storage; the choice still applies to this visit.
    }
  };

  const refreshDemoStatus = useCallback(() => {
    fetch(apiUrl('/api/demo-status'))
      .then((res) => (res.ok ? res.json() : null))
      .then((data: DemoStatus | null) => data && setDemoStatus(data))
      .catch(() => {
        // The demo-status endpoint is optional; the nav just omits the run count.
      });
    fetch(apiUrl('/api/llm/status'))
      .then((res) => (res.ok ? res.json() : null))
      .then((data: LlmStatus | null) => data && setLlmStatus(data))
      .catch(() => {
        // Same for provider capacity.
      });
  }, []);

  useEffect(() => {
    refreshDemoStatus();
  }, [refreshDemoStatus]);

  return (
    <Theme theme={themes[defaultThemeSlug]} mode={mode}>
      <LinkProvider component={RouterLink}>
        <Backdrop />
        <AppShell
          height="auto"
          variant="surface"
          topNav={
            <SiteNav
              demoStatus={demoStatus}
              llmStatus={llmStatus}
              mode={mode}
              onModeChange={chooseMode}
            />
          }
        >
          <Suspense
            fallback={
              <VStack padding={10} hAlign="center">
                <Spinner aria-label="Loading page" />
              </VStack>
            }
          >
            <Routes>
              <Route path="/" element={<LandingPage />} />
              <Route
                path="/fix"
                element={<FixBugPage demoStatus={demoStatus} onRunStarted={refreshDemoStatus} />}
              />
              <Route path="/backlog" element={<BacklogPage onRunStarted={refreshDemoStatus} />} />
              <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </AppShell>
      </LinkProvider>
    </Theme>
  );
}

export default App;
