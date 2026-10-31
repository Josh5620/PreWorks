import { ZONE_NAMES, plainRefs, type CityMap, type DecisionEntry } from '../api';

interface Props {
  /** The tick's decisions, or null while they load. */
  decisions: DecisionEntry[] | null;
  /** False for a run without a decider (Stage 2): nothing ever decides. */
  hasDecisions: boolean;
  /** The highlighted agent, if any. */
  selected: number | null;
  onSelect: (agentId: number | null) => void;
  map: CityMap | null;
}

const ACTION_TEXT: Record<NonNullable<DecisionEntry['action']>, string> = {
  do_nothing: 'does nothing',
  talk_to: 'talks to',
  share_news: 'shares news with',
  move_to: 'goes to',
  avoid: 'avoids',
};

const TRIGGER_TEXT: Record<NonNullable<DecisionEntry['trigger_kind']>, string> = {
  onset: 'after a disruption started',
  change: 'after a disruption changed',
  ended: 'after a disruption ended',
  news: 'after hearing news',
  conversation: 'after a conversation',
  delay: 'after being held up',
  routine: 'during their routine',
};

export function decisionText(d: DecisionEntry, map: CityMap | null): string {
  if (d.call_kind === 'reflect') return 'thinks it over';
  if (d.action === null) return 'made no decision';
  return d.target ? `${ACTION_TEXT[d.action]} ${plainRefs(d.target, map)}` : ACTION_TEXT[d.action];
}

export function triggerText(d: DecisionEntry): string | null {
  return d.trigger_kind ? TRIGGER_TEXT[d.trigger_kind] : null;
}

/** The resident's own upset level, out of 10. */
export function upsetText(d: DecisionEntry): string | null {
  if (d.upset_raw === null) return null;
  return `Upset ${(Math.max(0, Math.min(1, d.upset_raw)) * 10).toFixed(0)} out of 10`;
}

export function DecisionBadges({ d }: { d: DecisionEntry }) {
  const reason = d.failure_reason?.replace(/_/g, ' ');
  return (
    <>
      {d.outcome !== 'applied' && (
        <span className="badge badge-bad" title={reason}>
          {d.outcome === 'requeued' ? 'AI reply failed, tried again next tick' : 'AI reply lost'}
        </span>
      )}
      {d.outcome === 'applied' && d.attempts > 1 && (
        <span className="badge" title={`Earlier failures: ${d.earlier_failures.join(', ') || 'none recorded'}`}>
          AI reply needed {d.attempts} tries
        </span>
      )}
      {d.injected && (
        <span className="badge badge-warn" title="A deliberately garbled test reply was injected">
          test reply
        </span>
      )}
    </>
  );
}

/** The "Decisions this tick" panel: who decided what, and clicking a row selects the resident. */
export default function DecisionList({ decisions, hasDecisions, selected, onSelect, map }: Props) {
  let body;
  if (!hasDecisions) {
    body = (
      <p className="hint">
        Residents in this run follow the distance rule, so they make no decisions and say nothing. Open a run that used
        an AI model to read what residents decided and said.
      </p>
    );
  } else if (decisions === null) {
    body = <p className="hint">Loading decisions…</p>;
  } else if (decisions.length === 0) {
    body = <p className="hint">Nobody decided anything at this moment. Move on to another tick.</p>;
  } else {
    body = (
      <ul className="decision-list">
        {decisions.map((d) => {
          const isSelected = d.agent_id === selected;
          const upset = upsetText(d);
          const trigger = triggerText(d);
          return (
            <li key={`${d.agent_id}-${d.call_kind}`}>
              <button
                type="button"
                className={isSelected ? 'decision selected' : 'decision'}
                aria-pressed={isSelected}
                title={d.call_kind === 'decide' && d.rationale ? plainRefs(d.rationale, map) : undefined}
                onClick={() => onSelect(isSelected ? null : d.agent_id)}
              >
                <span className="decision-head">
                  <strong>Resident {d.agent_id}</strong>
                  <span className="muted">{ZONE_NAMES[d.zone]}</span>
                  <span>{decisionText(d, map)}</span>
                  {trigger && <span className="muted">{trigger}</span>}
                  <DecisionBadges d={d} />
                </span>
                {d.utterance && <q className="utterance">{plainRefs(d.utterance, map)}</q>}
                {d.call_kind === 'reflect' && d.rationale && (
                  <span className="reflection">{plainRefs(d.rationale, map)}</span>
                )}
                {upset && <span className="muted small-text">{upset}</span>}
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
        <h2>What residents decided{decisions && decisions.length > 0 ? ` (${decisions.length})` : ''}</h2>
      </div>
      {hasDecisions && decisions !== null && decisions.length > 0 && (
        <p className="hint">Click a resident to find them on the map and see their history.</p>
      )}
      {body}
    </section>
  );
}
