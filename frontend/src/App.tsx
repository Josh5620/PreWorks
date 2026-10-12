import { useEffect, useState } from 'react';
import { fetchHealth, type Health } from './api';

type State =
  | { kind: 'loading' }
  | { kind: 'ok'; health: Health }
  | { kind: 'error'; message: string };

export default function App() {
  const [state, setState] = useState<State>({ kind: 'loading' });

  useEffect(() => {
    fetchHealth()
      .then((health) => setState({ kind: 'ok', health }))
      .catch((error: Error) => setState({ kind: 'error', message: error.message }));
  }, []);

  return (
    <main className="page">
      <h1>Agent Sandbox</h1>
      <p className="subtitle">Urban disruption sentiment simulation</p>

      <section className="card">
        <h2>Backend</h2>
        {state.kind === 'loading' && <p>Connecting…</p>}
        {state.kind === 'error' && (
          <p className="bad">Not reachable: {state.message}. Start the API on port 8000.</p>
        )}
        {state.kind === 'ok' && (
          <dl>
            <dt>Status</dt>
            <dd className="good">{state.health.status}</dd>
            <dt>Version</dt>
            <dd>{state.health.version}</dd>
            <dt>Simulation model</dt>
            <dd>{state.health.sim_model ?? 'not set'}</dd>
            <dt>OpenRouter key</dt>
            <dd>{state.health.openrouter_key_set ? 'set' : 'missing'}</dd>
            <dt>Gemini key</dt>
            <dd>{state.health.gemini_key_set ? 'set' : 'missing'}</dd>
          </dl>
        )}
      </section>
    </main>
  );
}
