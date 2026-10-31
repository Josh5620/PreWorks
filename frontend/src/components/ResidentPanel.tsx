import { useEffect, useState } from 'react';
import {
  ZONE_NAMES,
  fetchResident,
  plainError,
  plainRefs,
  tickLabel,
  type CityMap,
  type ResidentDetail,
} from '../api';
import { DecisionBadges, decisionText, triggerText, upsetText } from './DecisionList';
import LineChart, { type ChartWindow } from './LineChart';

interface Props {
  runId: string;
  agentId: number;
  /** The viewer's position: memories formed after it are not shown yet. */
  tick: number;
  nTicks: number;
  windows: ChartWindow[];
  map: CityMap | null;
  onSeek: (tick: number) => void;
  onClose: () => void;
}

const MEMORY_KINDS: Record<string, string> = {
  observation: 'Noticed',
  event: 'Went through',
  conversation: 'Heard in a conversation',
  news: 'Heard as news',
  reflection: 'Concluded',
};

/** One resident across the whole run: who they are, how upset, what they did and remember. */
export default function ResidentPanel({ runId, agentId, tick, nTicks, windows, map, onSeek, onClose }: Props) {
  const [detail, setDetail] = useState<ResidentDetail | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    setDetail(null);
    setError(null);
    fetchResident(runId, agentId)
      .then((d) => !cancelled && setDetail(d))
      .catch((e: Error) => !cancelled && setError(plainError(e.message)));
    return () => {
      cancelled = true;
    };
  }, [runId, agentId]);

  const memories = detail ? detail.memories.filter((m) => m.tick <= tick).reverse() : [];
  const hidden = detail ? detail.memories.length - memories.length : 0;

  return (
    <section className="card resident" aria-label={`Resident ${agentId}`}>
      <div className="resident-head">
        <h2>
          Resident {agentId}
          {detail && <span className="muted"> {ZONE_NAMES[detail.zone]}</span>}
        </h2>
        <button type="button" className="link small-text" onClick={onClose}>
          Close
        </button>
      </div>
      {error && <p className="bad">{error}</p>}
      {!detail && !error && <p className="hint">Loading this resident…</p>}
      {detail && (
        <>
          <details>
            <summary className="small-text">About this resident</summary>
            <dl className="traits">
              {detail.traits.map((t) => (
                <div key={t.name} style={{ display: 'contents' }}>
                  <dt>{t.name}</dt>
                  <dd>{t.value}</dd>
                </div>
              ))}
            </dl>
          </details>

          <h3>How upset they were</h3>
          <figure className="chart">
            <LineChart
              lines={[
                {
                  key: 'burden',
                  label: 'Upset',
                  className: 'series-all',
                  points: detail.burden.map(([t, b]): [number, number] => [t, b * 100]),
                },
              ]}
              nTicks={nTicks}
              tick={tick}
              windows={windows}
              onSeek={onSeek}
              label={`How upset resident ${agentId} was over time, from 0 to 100`}
            />
          </figure>

          <h3>Their reactions ({detail.decisions.length})</h3>
          {detail.decisions.length === 0 ? (
            <p className="hint">This resident made no decisions in this run.</p>
          ) : (
            <ul className="resident-list">
              {detail.decisions.map(({ tick: at, decision: d }) => {
                const upset = upsetText(d);
                const trigger = triggerText(d);
                return (
                  <li key={`${at}-${d.call_kind}`} className={at > tick ? 'later' : undefined}>
                    <button type="button" className="link small-text" onClick={() => onSeek(at)}>
                      {tickLabel(at)}
                    </button>{' '}
                    <span>
                      {decisionText(d, map)}
                      {trigger ? ` ${trigger}` : ''}
                    </span>{' '}
                    <DecisionBadges d={d} />
                    {d.utterance && (
                      <>
                        {' '}
                        <q className="utterance">{plainRefs(d.utterance, map)}</q>
                      </>
                    )}
                    {d.rationale && <span className="resident-why">{plainRefs(d.rationale, map)}</span>}
                    {upset && <span className="muted small-text">{upset}</span>}
                  </li>
                );
              })}
            </ul>
          )}

          <h3>What they remember by {tickLabel(tick).toLowerCase()} ({memories.length})</h3>
          {memories.length === 0 ? (
            <p className="hint">
              {detail.memories.length === 0
                ? 'This run stored no memories for this resident.'
                : 'Nothing yet. Move forward in the run to see what they come to remember.'}
            </p>
          ) : (
            <ul className="resident-list">
              {memories.map((m) => (
                <li key={m.memory_id}>
                  <strong>{MEMORY_KINDS[m.kind] ?? m.kind}</strong>{' '}
                  <span className="muted small-text">{tickLabel(m.tick)}</span>
                  <span className="resident-why">{plainRefs(m.content, map)}</span>
                </li>
              ))}
            </ul>
          )}
          {hidden > 0 && memories.length > 0 && (
            <p className="hint">{hidden} more formed later in the run.</p>
          )}
        </>
      )}
    </section>
  );
}
