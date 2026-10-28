import { ZONE_NAMES, type DecisionEntry } from '../api';

interface Props {
  /** The tick's decisions, or null while they load. */
  decisions: DecisionEntry[] | null;
  /** False for a run without a decider (Stage 2): nothing ever decides. */
  hasDecisions: boolean;
  /** The highlighted agent, if any. */
  selected: number | null;
  onSelect: (agentId: number | null) => void;
}

const ACTION_TEXT: Record<NonNullable<DecisionEntry['action']>, string> = {
  do_nothing: 'does nothing',
  talk_to: 'talks to',
  share_news: 'shares news with',
  move_to: 'goes to',
  avoid: 'avoids',
};

function what(d: DecisionEntry): string {
  if (d.call_kind === 'reflect') return 'reflects';
  if (d.action === null) return 'no decision';
  return d.target ? `${ACTION_TEXT[d.action]} ${d.target}` : ACTION_TEXT[d.action];
}

function upset(d: DecisionEntry): string | null {
  if (d.upset_raw === null) return null;
  const raw = `upset ${d.upset_raw.toFixed(2)}`;
  if (d.upset_applied === null) return `${raw} (not charged)`;
  const charged = d.charged !== null && d.charged > 0 ? ` · burden +${d.charged.toFixed(2)}` : '';
  return `${raw} → ${d.upset_applied.toFixed(2)}${charged}`;
}

function Badges({ d }: { d: DecisionEntry }) {
  return (
    <>
      {d.outcome !== 'applied' && (
        <span className="badge badge-bad">
          {d.outcome === 'requeued' ? 'failed, retried next tick' : 'lost'}
          {d.failure_reason ? `: ${d.failure_reason.replace(/_/g, ' ')}` : ''}
        </span>
      )}
      {d.outcome === 'applied' && d.attempts > 1 && (
        <span className="badge" title={`Earlier failures: ${d.earlier_failures.join(', ') || 'none recorded'}`}>
          {d.attempt === 3 ? 'retried next tick' : 'repaired'} · {d.attempts} attempts
        </span>
      )}
      {d.failure_reason === 'out_of_range' && <span className="badge badge-warn">upset out of range</span>}
      {d.injected && (
        <span className="badge badge-warn" title="A deliberately garbled test reply was injected">
          injected
        </span>
      )}
    </>
  );
}

/** The "Decisions this tick" panel: who decided what, and clicking a row highlights the agent. */
export default function DecisionList({ decisions, hasDecisions, selected, onSelect }: Props) {
  let body;
  if (!hasDecisions) {
    body = <p className="hint">This run has no AI decisions.</p>;
  } else if (decisions === null) {
    body = <p className="hint">Loading decisions…</p>;
  } else if (decisions.length === 0) {
    body = <p className="hint">No decisions this tick.</p>;
  } else {
    body = (
      <ul className="decision-list">
        {decisions.map((d) => {
          const isSelected = d.agent_id === selected;
          const upsetText = upset(d);
          return (
            <li key={`${d.agent_id}-${d.call_kind}`}>
              <button
                type="button"
                className={isSelected ? 'decision selected' : 'decision'}
                aria-pressed={isSelected}
                title={d.call_kind === 'decide' && d.rationale ? d.rationale : undefined}
                onClick={() => onSelect(isSelected ? null : d.agent_id)}
              >
                <span className="decision-head">
                  <strong>A{d.agent_id}</strong>
                  <span className="muted">{ZONE_NAMES[d.zone]}</span>
                  <span>{what(d)}</span>
                  {d.trigger_kind && <span className="muted">after {d.trigger_kind}</span>}
                  <Badges d={d} />
                </span>
                {d.utterance && <q className="utterance">{d.utterance}</q>}
                {d.call_kind === 'reflect' && d.rationale && <span className="reflection">{d.rationale}</span>}
                {upsetText && <span className="muted small-text">{upsetText}</span>}
              </button>
            </li>
          );
        })}
      </ul>
    );
  }
  return (
    <section className="card viewer-decisions">
      <div className="decisions-head">
        <h2>Decisions this tick{decisions && decisions.length > 0 ? ` (${decisions.length})` : ''}</h2>
        {selected !== null && (
          <button type="button" className="link small-text" onClick={() => onSelect(null)}>
            Clear highlight of A{selected}
          </button>
        )}
      </div>
      {body}
    </section>
  );
}
