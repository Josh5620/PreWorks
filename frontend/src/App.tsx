import { useEffect, useState } from 'react';
import { fetchHealth, type RunStatusResponse } from './api';
import RunList from './components/RunList';
import RunProgress from './components/RunProgress';
import SetupPanel, { DEFAULT_DRAFT, type SetupDraft } from './components/SetupPanel';
import Viewer from './components/Viewer';

type Screen =
  | { kind: 'setup' }
  | { kind: 'progress'; runId: string }
  | { kind: 'viewer'; run: RunStatusResponse };

export default function App() {
  const [screen, setScreen] = useState<Screen>({ kind: 'setup' });
  const [draft, setDraft] = useState<SetupDraft>(DEFAULT_DRAFT);
  const [runsKey, setRunsKey] = useState(0);
  const [backend, setBackend] = useState<'checking' | 'up' | 'down'>('checking');

  useEffect(() => {
    fetchHealth()
      .then(() => setBackend('up'))
      .catch(() => setBackend('down'));
  }, []);

  const selected = screen.kind === 'progress' ? screen.runId : screen.kind === 'viewer' ? screen.run.run_id : null;
  const refreshRuns = () => setRunsKey((k) => k + 1);

  return (
    <div className="app">
      <header className="app-header">
        <div>
          <h1>Agent sandbox</h1>
          <p className="subtitle">Urban disruption sentiment simulation</p>
        </div>
        <span className={`backend backend-${backend}`}>
          {backend === 'checking' ? 'Checking backend…' : backend === 'up' ? 'Backend connected' : 'Backend not reachable on port 8000'}
        </span>
      </header>
      <div className="layout">
        <aside className="sidebar">
          <RunList
            selected={selected}
            refreshKey={runsKey}
            onOpen={(runId) => setScreen({ kind: 'progress', runId })}
            onNew={() => setScreen({ kind: 'setup' })}
          />
        </aside>
        <main className="main">
          {screen.kind === 'setup' && (
            <SetupPanel
              draft={draft}
              onChange={setDraft}
              onStarted={(runId) => {
                refreshRuns();
                setScreen({ kind: 'progress', runId });
              }}
            />
          )}
          {screen.kind === 'progress' && (
            <RunProgress
              key={screen.runId}
              runId={screen.runId}
              onSettled={refreshRuns}
              onReady={(run) => setScreen({ kind: 'viewer', run })}
            />
          )}
          {screen.kind === 'viewer' && <Viewer run={screen.run} />}
        </main>
      </div>
    </div>
  );
}
