import { useEffect, useState } from 'react';
import { fetchHealth, type Health, type RunStatusResponse } from './api';
import Compare from './components/Compare';
import RunList from './components/RunList';
import RunProgress from './components/RunProgress';
import SetupPanel, { DEFAULT_DRAFT, draftFromRun, type SetupDraft } from './components/SetupPanel';
import Viewer from './components/Viewer';

type Screen =
  | { kind: 'setup' }
  | { kind: 'progress'; runId: string }
  | { kind: 'viewer'; run: RunStatusResponse }
  | { kind: 'compare'; initial: string[] };

export default function App() {
  const [screen, setScreen] = useState<Screen>({ kind: 'setup' });
  const [draft, setDraft] = useState<SetupDraft>(DEFAULT_DRAFT);
  const [runsKey, setRunsKey] = useState(0);
  const [health, setHealth] = useState<Health | 'checking' | 'down'>('checking');

  useEffect(() => {
    fetchHealth()
      .then(setHealth)
      .catch(() => setHealth('down'));
  }, []);

  const selected = screen.kind === 'progress' ? screen.runId : screen.kind === 'viewer' ? screen.run.run_id : null;
  const refreshRuns = () => setRunsKey((k) => k + 1);
  const openRun = (runId: string) => setScreen({ kind: 'progress', runId });

  function reuse(run: RunStatusResponse) {
    setDraft(draftFromRun(run));
    setScreen({ kind: 'setup' });
  }

  return (
    <div className="app">
      <header className="app-header">
        <div>
          <h1>Agent sandbox</h1>
          <p className="subtitle">Try out disruptions in a simulated Kuala Lumpur neighbourhood and see how residents react</p>
        </div>
        {health === 'down' && (
          <span className="backend backend-down" role="alert">
            The simulation is not running. Start the backend on port 8000, then reload this page.
          </span>
        )}
      </header>
      <div className="layout">
        <aside className="sidebar">
          <RunList
            selected={selected}
            refreshKey={runsKey}
            onOpen={openRun}
            onNew={() => {
              setDraft(DEFAULT_DRAFT);
              setScreen({ kind: 'setup' });
            }}
            onCompare={() => setScreen({ kind: 'compare', initial: [] })}
          />
        </aside>
        <main className="main">
          {screen.kind === 'setup' && (
            <SetupPanel
              draft={draft}
              onChange={setDraft}
              respondents={typeof health === 'object' ? health.respondents : null}
              onStarted={(runId) => {
                refreshRuns();
                openRun(runId);
              }}
            />
          )}
          {screen.kind === 'progress' && (
            <RunProgress
              key={screen.runId}
              runId={screen.runId}
              onSettled={refreshRuns}
              onReady={(run) => setScreen({ kind: 'viewer', run })}
              onReuse={reuse}
            />
          )}
          {screen.kind === 'viewer' && (
            <Viewer
              run={screen.run}
              onReuse={reuse}
              onCompare={() => setScreen({ kind: 'compare', initial: [] })}
              onRenamed={(run) => {
                setScreen({ kind: 'viewer', run });
                refreshRuns();
              }}
            />
          )}
          {screen.kind === 'compare' && <Compare initial={screen.initial} onOpen={openRun} />}
        </main>
      </div>
    </div>
  );
}
