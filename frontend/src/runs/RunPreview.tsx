import { useEffect, useState } from 'react';
import { DECIDER_LABELS, KIND_LABELS, dayOf, plainRefs, runLabel, tickLabel, townFacts, type RunListItem } from '../api';
import { mostUpsetQuote, useWorstMoment } from '../lib/peek';
import { peakOf } from '../lib/upset';
import { madeText, indexText } from '../lib/words';
import { href } from '../router';
import { Icon, SIGN, SignIcon } from '../ui/Icons';
import { ErrText, StatusBadge } from '../ui/kit';
import MiniTown from '../ui/MiniTown';

/** A run's setup on one line: who decided, its disruption signs, then the numbers. */
export function RunFacts({ run, more = [] }: { run: RunListItem; more?: string[] }) {
  const kinds = (run.config.disruptions ?? []).map((d) => d.kind);
  const days = Math.round((run.config.n_ticks ?? run.n_ticks) / 4);
  return (
    <span className="set">
      <span>{DECIDER_LABELS[run.decider]}</span>
      <span className="signs" role="img" aria-label={kinds.length ? kinds.map((k) => KIND_LABELS[k]).join(', ') : 'No disruptions'}>
        {kinds.length ? kinds.map((k, i) => <SignIcon key={i} name={SIGN[k]} />) : 'No disruptions'}
      </span>
      {[
        `${run.config.n_agents ?? '?'} residents`,
        `${days} day${days === 1 ? '' : 's'}`,
        `residents seed ${run.config.seed ?? '?'}`,
        ...townFacts(run.config),
        ...more,
      ].map((f, i) => (
        <span key={i}>{f}</span>
      ))}
    </span>
  );
}

/** The index over the run: an ink line on a soft upset area, with a dot on the worst moment. */
function Spark({ series, peak }: { series: [number, number][]; peak: number }) {
  const last = series[series.length - 1][0] || 1;
  const x = (t: number) => (t / last) * 100;
  const top = series.find(([t]) => t === peak)?.[1] ?? 0;
  // Scaled to the run's own peak, for its shape; the caption gives the number.
  const y = (v: number) => 54 - (v / Math.max(top, 1)) * 46;
  const line = series.map(([t, v], i) => `${i ? 'L' : 'M'}${x(t).toFixed(2)} ${y(v).toFixed(2)}`).join('');
  return (
    <div className="spark">
      <div className="plot notebook">
        <svg viewBox="0 0 100 56" preserveAspectRatio="none" aria-hidden="true">
          <path className="area" d={`${line}L${x(series[series.length - 1][0])} 56L${x(series[0][0])} 56Z`} />
          <path className="line" d={line} vectorEffect="non-scaling-stroke" />
        </svg>
        <span className="peak" style={{ left: `${x(peak)}%`, top: `${y(top)}px` }} />
      </div>
      <div className="ends tiny" aria-hidden="true">
        <span>Day 1</span>
        <span>Day {dayOf(last)}</span>
      </div>
    </div>
  );
}

type Quote = { agentId: number; text: string; tick: number } | null | 'loading';

/** The picked run at its worst moment: the town then, the index over the run and what the most upset resident said. */
export default function RunPreview({ run, series, noIndex = false }: { run: RunListItem; series: [number, number][] | null; noIndex?: boolean }) {
  const live = run.status === 'running' || run.status === 'pending';
  const peak = series ? peakOf(series) : null;
  const moment = useWorstMoment(run.run_id, run.config, peak);
  const [quote, setQuote] = useState<Quote>('loading');
  const spoke = run.decider !== 'none';

  useEffect(() => {
    setQuote('loading');
    if (!spoke || peak === null) return;
    let gone = false;
    mostUpsetQuote(run.run_id, peak)
      .then((q) => !gone && setQuote(q))
      .catch(() => !gone && setQuote(null));
    return () => {
      gone = true;
    };
  }, [run.run_id, peak, spoke]);

  const label = runLabel(run);
  const worst = series && series.length ? indexText(Math.max(0, ...series.map(([, v]) => v))) : null;
  const ended =
    run.status === 'stopped'
      ? 'Stopped early, so it has no worst moment to show.'
      : run.status === 'failed'
        ? 'This run failed, so it has no worst moment to show.'
        : null;

  return (
    <section className="entry preview" aria-label="Run preview">
      <header>
        <div className="top">
          <h2>{label}</h2>
          <a className="btn primary" href={href({ name: 'run', id: run.run_id })}>
            {live ? 'Watch' : 'Open'}
            <Icon name="open" />
          </a>
        </div>
        <div className="sub">
          <StatusBadge status={run.status} invalid={run.invalid} done={run.ticks_done} total={run.n_ticks} />
          <RunFacts run={run} more={[`made ${madeText(run.created_at)}`]} />
        </div>
      </header>

      <figure>
        <figcaption>
          {peak !== null && worst !== null ? (
            <span className="worst">
              <span className="lab">Worst moment</span>
              <span className="when">{tickLabel(peak)}</span>
              <span className="fig">
                <span className="lab">whole town</span>
                <b className="reading">{worst}</b>
                <span className="unit">of 10</span>
              </span>
            </span>
          ) : live ? (
            'Still running: the worst moment shows once it finishes.'
          ) : noIndex && !ended ? (
            <span className="err" role="alert">
              <Icon name="alert" small />
              <span>
                <ErrText what="Couldn’t load this run’s index, so its worst moment is unknown." fix="Check the simulator is running, then reload this page." />
              </span>
            </span>
          ) : (
            (ended ?? 'Finding the worst moment…')
          )}
        </figcaption>
        {moment === 'failed' ? (
          <p className="err" role="alert">
            <Icon name="alert" small />
            <span>
              <ErrText what="Couldn’t load this run’s worst moment." fix="Check the simulator is running, then pick the run again." />
            </span>
          </p>
        ) : moment ? (
          <MiniTown
            moment={moment}
            disruptions={run.config.disruptions ?? []}
            label={peak === null ? `The town of ${label}` : `The town at the worst moment of ${label}, ${tickLabel(peak)}`}
          />
        ) : (
          <div className="minitown loading" />
        )}
      </figure>

      {series && peak !== null && series.length > 1 && <Spark series={series} peak={peak} />}

      {peak !== null && (
        <div className="said">
          {!spoke ? (
            <p className="none">This run used the distance rule, so residents said nothing.</p>
          ) : quote === 'loading' ? (
            <p className="none">Finding what residents said…</p>
          ) : quote === null ? (
            <p className="none">No resident spoke around the worst moment.</p>
          ) : (
            <figure>
              <blockquote className="voice">“{plainRefs(quote.text, moment && moment !== 'failed' ? moment.map : null)}”</blockquote>
              <figcaption>
                <span className="who">Resident {quote.agentId}</span>, {tickLabel(quote.tick)}
              </figcaption>
            </figure>
          )}
        </div>
      )}

    </section>
  );
}
