import { useEffect, useRef, useState, type ReactNode } from 'react';
import {
  KIND_LABELS,
  dayOf,
  daysOf,
  fetchCompareReport,
  plainError,
  runLabel,
  tickLabel,
  writeCompareReport,
  type CompareReport,
  type RunStatusResponse,
} from '../api';
import { href } from '../router';
import { linePoints, niceMax } from '../lib/chart';
import { RUN_SLOTS, token } from '../lib/colour';
import { useSize } from '../lib/useSize';
import { strengthWord, indexText } from '../lib/words';
import { Icon, SIGN, SignIcon } from '../ui/Icons';
import { ErrText, Note } from '../ui/kit';
import '../styles/report.css';

type Compared = CompareReport['runs'][number];

const one = (v: number) => (Math.round(v * 10) / 10).toFixed(1);
const labelOf = (c: Compared) => runLabel(c.run as RunStatusResponse);

/** A run's line colour on the paper sheet: the first run in dark map ink (the app's run-1 ink is light, for the dark screens). */
const inkOf = (slot: number) => token(slot === 0 ? '--map-ink' : RUN_SLOTS[slot].colour);

function Key({ slot }: { slot: number }) {
  return (
    <svg className="ckey" viewBox="0 0 34 12" aria-hidden="true">
      <line x1="1" y1="6" x2="33" y2="6" stroke={inkOf(slot)} strokeWidth="2.5" strokeDasharray={RUN_SLOTS[slot].dash || undefined} strokeLinecap="round" />
    </svg>
  );
}

/** The runs' disruption index on one small chart, one line style per run as in the keys. */
function PlansChart({ runs }: { runs: Compared[] }) {
  const box = useRef<HTMLDivElement>(null);
  const { w } = useSize(() => box.current, 640);
  const H = 170;
  const L = 30;
  const R = 8;
  const TOP = 8;
  const BOTTOM = 22;
  const series = runs.map((c) => {
    const out: number[] = [];
    for (const [t, v] of c.index.all) out[t] = v;
    return out;
  });
  const T = Math.max(1, ...runs.map((c) => c.run.n_ticks));
  const max = niceMax(Math.max(0, ...series.flat()));
  const x = (t: number) => L + (t / T) * (w - L - R);
  const y = (v: number) => TOP + (1 - v / max) * (H - TOP - BOTTOM);
  const ink = token('--map-ink');
  const days = Math.ceil(daysOf(T));
  const marks = [...new Set([1, Math.round((days + 1) / 2), days])];
  const label = `Whole-town upset over ${days} days: ${runs.map((c) => `${labelOf(c)}, peak ${indexText(c.report.peak_index)}`).join('; ')}.`;
  return (
    <div className="rchart" ref={box}>
      <svg width={w} height={H} viewBox={`0 0 ${w} ${H}`} role="img" aria-label={label}>
        {[0, max / 2, max].map((v) => (
          <g key={v}>
            <line x1={L} x2={w - R} y1={y(v)} y2={y(v)} stroke={ink} strokeOpacity={0.12} />
            <text x={L - 6} y={y(v) + 3.5} textAnchor="end" className="axis">
              {v}
            </text>
          </g>
        ))}
        {marks.map((d, i) => {
          const last = i === marks.length - 1 && d > 1;
          return (
            <text key={d} x={last ? x(T) : x((d - 1) * 4)} y={H - 6} textAnchor={i === 0 ? 'start' : last ? 'end' : 'middle'} className="axis">
              Day {d}
            </text>
          );
        })}
        {series.map((s, i) => (
          <polyline
            key={runs[i].run.run_id}
            points={linePoints(s, x, y)}
            fill="none"
            stroke={inkOf(i)}
            strokeWidth={1.8}
            strokeDasharray={RUN_SLOTS[i].dash || undefined}
            strokeLinejoin="round"
          />
        ))}
      </svg>
      <p className="tiny chartkey">
        {runs.map((c, i) => (
          <span key={c.run.run_id} className="runhead">
            <Key slot={i} />
            {labelOf(c)}
          </span>
        ))}
      </p>
    </div>
  );
}

/** Short facts side by side, laid out with a gap rather than joined with dots. */
function Facts({ parts, className }: { parts: string[]; className?: string }) {
  return (
    <span className={className ? `facts ${className}` : 'facts'}>
      {parts.map((p, i) => (
        <span key={i}>{p}</span>
      ))}
    </span>
  );
}

function Pips({ n }: { n: number }) {
  return (
    <span className="pips" aria-hidden="true">
      {[1, 2, 3, 4, 5].map((k) => (
        <i key={k} className={k <= n ? 'on' : undefined} />
      ))}
    </span>
  );
}

/** One row of the numbers table: a value per run (lower is better), the lowest marked, and for two runs their difference. */
interface Row {
  name: string;
  value: (c: Compared) => number | null;
  show: (v: number) => string;
  sub?: (c: Compared) => string | null;
}

const ROWS: Row[] = [
  { name: 'Disruption index', value: (c) => c.report.hit_index, show: one, sub: (c) => `${c.report.hit_residents} residents reached` },
  {
    name: 'Whole-town peak',
    value: (c) => c.report.peak_index,
    show: one,
    sub: (c) => tickLabel(c.report.peak_tick),
  },
  { name: 'Upset at the worst moment', value: (c) => c.report.upset_at_peak, show: String, sub: (c) => `of ${c.report.residents}` },
  { name: 'Upset at some point', value: (c) => c.upset_ever, show: String, sub: (c) => `of ${c.report.residents}` },
  {
    name: 'Time lost per resident a day',
    value: (c) => c.report.lost_disrupted,
    show: one,
    sub: (c) => (c.report.lost_undisrupted === null ? 'on days with a disruption' : `against ${one(c.report.lost_undisrupted)} on days without`),
  },
];

function NumbersTable({ runs }: { runs: Compared[] }) {
  const two = runs.length === 2;
  return (
    <div className="tablewrap">
      <table className="data cmpnum">
        <thead>
          <tr>
            <th scope="col">Measure</th>
            {runs.map((c, i) => (
              <th key={c.run.run_id} scope="col" className="n">
                <span className="runhead">
                  <Key slot={i} />
                  {labelOf(c)}
                </span>
              </th>
            ))}
            {two && (
              <th scope="col" className="n">
                Difference
              </th>
            )}
          </tr>
        </thead>
        <tbody>
          {ROWS.map((row) => {
            const vs = runs.map(row.value);
            const known = vs.filter((v): v is number => v !== null).map((v) => Number(row.show(v)));
            const best = known.length > 1 && new Set(known).size > 1 ? Math.min(...known) : null;
            const diff = two && vs[0] !== null && vs[1] !== null ? Number(row.show(vs[0])) - Number(row.show(vs[1])) : null;
            return (
              <tr key={row.name}>
                <th scope="row">{row.name}</th>
                {runs.map((c, i) => {
                  const v = vs[i];
                  const isBest = v !== null && Number(row.show(v)) === best;
                  return (
                    <td key={c.run.run_id} className={isBest ? 'n num best' : 'n num'}>
                      {v === null ? '–' : row.show(v)}
                      {isBest && <span className="besttag"> lowest</span>}
                      {v !== null && row.sub?.(c) && <span className="tiny">{row.sub(c)}</span>}
                    </td>
                  );
                })}
                {two && <td className={diff === null || diff === 0 ? 'n num' : diff < 0 ? 'n num diff better' : 'n num diff worse'}>{diff === null || diff === 0 ? '–' : `${diff > 0 ? '+' : '−'}${row.show(Math.abs(diff))}`}</td>}
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="tiny foot">
        <Facts
          parts={[
            'Lower is better on every row',
            'Index out of 10',
            'Upset means 5 or more out of 10',
            'Time lost in steps, on days with a disruption',
            ...(runs.length === 2 ? ['Difference: first run minus second'] : []),
          ]}
        />
      </p>
    </div>
  );
}

/** One run's disruptions and its most upset resident's words. */
function RunBlock({ c, slot }: { c: Compared; slot: number }) {
  const ds = [...c.report.disruptions].sort((x, y) => x.start_tick - y.start_tick || x.disruption_id - y.disruption_id);
  const q = c.report.quotes[0];
  return (
    <section className="cmprun" aria-label={labelOf(c)}>
      <h3>
        <Key slot={slot} />
        {labelOf(c)}
      </h3>
      {ds.length ? (
        <div className="tablewrap">
          <table className="data feas">
            <thead>
              <tr>
                <th>Where</th>
                <th>When</th>
                <th className="n">Reached</th>
                <th className="n">Upset</th>
              </tr>
            </thead>
            <tbody>
              {ds.map((d) => (
                <tr key={d.disruption_id}>
                  <td>
                    <span className="dname">
                      <SignIcon name={SIGN[d.kind]} />
                      <span>
                        <b>{d.where ?? KIND_LABELS[d.kind]}</b>
                        <Facts className="tiny" parts={[KIND_LABELS[d.kind], strengthWord(d.severity)]} />
                      </span>
                    </span>
                  </td>
                  <td className="num">{dayOf(d.start_tick) === dayOf(d.end_tick) ? `Day ${dayOf(d.start_tick)}` : `Day ${dayOf(d.start_tick)} to ${dayOf(d.end_tick)}`}</td>
                  <td className="n">{d.reached}</td>
                  <td className="n">
                    {d.upset_nearby} of {d.reached}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="subtle">No disruptions in this run.</p>
      )}
      {q ? (
        <figure className="quote">
          <p className="tiny">The most upset resident who spoke</p>
          <blockquote className="voice">“{q.text}”</blockquote>
          <figcaption className="tiny">
            <Facts parts={[`Resident ${q.agent_id}`, q.street, tickLabel(q.tick)].filter((x): x is string => !!x)} />
          </figcaption>
        </figure>
      ) : (
        <p className="subtle">No resident spoke in this run.</p>
      )}
    </section>
  );
}

/** 2 to 4 finished runs as one printable report: the numbers side by side, counted reasons, each run's disruptions and voice, and the written comparison. */
export default function ComparisonReportPage({ runIds }: { runIds: string[] }) {
  const [rep, setRep] = useState<CompareReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [writing, setWriting] = useState(false);
  const asked = useRef(false);
  const mounted = useRef(true);
  useEffect(() => () => void (mounted.current = false), []);

  useEffect(() => {
    let live = true;
    fetchCompareReport(runIds)
      .then((r) => live && setRep(r))
      .catch((e: unknown) => live && setError(e instanceof Error ? plainError(e.message) : 'The comparison report could not be loaded.'));
    return () => {
      live = false;
    };
  }, [runIds]);

  const write = async (retry = false) => {
    setWriting(true);
    try {
      const r = await writeCompareReport(runIds, retry);
      if (mounted.current) setRep(r);
    } catch (e) {
      if (mounted.current) setRep((r) => r && { ...r, analysis_state: 'failed', note: e instanceof Error ? plainError(e.message) : 'The written comparison could not be made.' });
    } finally {
      if (mounted.current) setWriting(false);
    }
  };

  // The first time the page opens with nothing written, write it; a re-render does not ask again.
  const state = rep?.analysis_state;
  useEffect(() => {
    if (state === 'can_write' && !asked.current) {
      asked.current = true;
      void write();
    }
    if (state !== 'writing') return;
    let live = true;
    const timer = window.setInterval(() => {
      fetchCompareReport(runIds)
        .then((r) => live && setRep(r))
        .catch(() => undefined);
    }, 3000);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state]);

  const back = (
    <a className="btn quiet" href={href({ name: 'compare', runs: runIds })}>
      <Icon name="back" small />
      Back to compare
    </a>
  );
  if (error)
    return (
      <div className="page">
        <div className="state">
          <h2>This comparison report can’t be shown</h2>
          <p>{error}</p>
          {back}
        </div>
      </div>
    );
  if (!rep)
    return (
      <div className="page" aria-busy="true">
        <p className="sr" role="status">
          Loading the comparison report…
        </p>
      </div>
    );

  const a = rep.analysis;
  const runs = rep.runs;
  const slotOf = new Map(runs.map((c, i) => [c.run.run_id, i]));
  const nameOf = new Map(runs.map((c) => [c.run.run_id, labelOf(c)]));
  const setup = [`${runs.length} runs`, `${Math.max(...runs.map((c) => daysOf(c.run.n_ticks)))} days`, `${runs[0].report.residents} residents`];

  let written: ReactNode;
  if (a)
    written = (
      <>
        <p className="ahead">{a.headline}</p>
        <div className="acols">
          <div>
            <h3>What differed</h3>
            <p className="summary">{a.what_differed}</p>
            <h3>Suggestions</h3>
            <ol className="suggest">
              {a.suggestions.map((s) => (
                <li key={s}>{s}</li>
              ))}
            </ol>
          </div>
          <div>
            <h3>How acceptable each plan is to residents</h3>
            <ul className="feaslist">
              {a.ratings.map((r) => (
                <li key={r.run_id}>
                  <span className="dname">
                    <Key slot={slotOf.get(r.run_id) ?? 0} />
                    <b>{nameOf.get(r.run_id) ?? r.run_id}</b>
                  </span>
                  <span className="rating" aria-label={`${r.rating} of 5`}>
                    <Pips n={r.rating} />
                    <span className="num">{r.rating} of 5</span>
                  </span>
                  <p className="why">{r.reason}</p>
                </li>
              ))}
            </ul>
            <p className="tiny">5 means residents would accept the plan, 1 means they would not.</p>
          </div>
        </div>
        <p className="tiny">Written by {a.model} from the figures on this page and the residents’ own words.</p>
      </>
    );
  else if (rep.analysis_state === 'can_write' || rep.analysis_state === 'writing')
    written = (
      <div className="write noprint">
        <p className="busy">Writing the analysis…</p>
      </div>
    );
  else if (rep.analysis_state === 'failed')
    written = (
      <div className="write">
        <Note warn>
          <ErrText what={rep.note ?? 'The written comparison could not be made.'} />
        </Note>
        <button type="button" className={writing ? 'btn busy noprint' : 'btn noprint'} disabled={writing} onClick={() => void write(true)}>
          {writing ? 'Writing the analysis…' : 'Try again'}
        </button>
      </div>
    );
  else written = <Note>{rep.note}</Note>;

  return (
    <div className="page report">
      <article className="sheet">
        <header className="rhead">
          <div className="rtitle">
            <h1>Comparison report</h1>
            <p className="setup">
              <Facts parts={setup} />
            </p>
            <p className="headline">{runs.map(labelOf).join(' against ')}</p>
          </div>
          <div className="ractions noprint">
            {back}
            <button type="button" className="btn primary" onClick={() => window.print()}>
              <Icon name="print" small />
              Print or save as PDF
            </button>
          </div>
        </header>

        <section className="rsec" aria-labelledby="nums-h">
          <h2 id="nums-h">Side by side</h2>
          <NumbersTable runs={runs} />
        </section>

        {rep.reasons.length > 0 && (
          <section className="rsec" aria-labelledby="reasons-h">
            <h2 id="reasons-h">What the figures show</h2>
            <p className="lede">Counted from the runs themselves.</p>
            <ul className="reasons">
              {rep.reasons.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          </section>
        )}

        <section className="rsec" aria-labelledby="chart-h">
          <h2 id="chart-h">Whole-town upset over the run</h2>
          <p className="lede">How upset the whole town was each quarter-day, out of 10.</p>
          <PlansChart runs={runs} />
        </section>

        <section className="rsec" aria-labelledby="runs-h">
          <h2 id="runs-h">Each plan’s disruptions</h2>
          <p className="lede">Reached: residents whose home or work was within reach. Upset: of those, how many reached 5 out of 10 while it was up.</p>
          <div className="cmpruns">
            {runs.map((c, i) => (
              <RunBlock key={c.run.run_id} c={c} slot={i} />
            ))}
          </div>
        </section>

        <section className="rsec ranalysis" aria-labelledby="analysis-h">
          <h2 id="analysis-h">Written comparison</h2>
          {written}
        </section>
      </article>
    </div>
  );
}
