import { useEffect, useMemo, useRef, useState } from 'react';
import {
  DECIDER_LABELS,
  KIND_LABELS,
  fetchIndex,
  fetchMapFor,
  fetchReport,
  dayOf,
  daysOf,
  fetchRun,
  plainError,
  plainRefs,
  residentsLabel,
  runLabel,
  tickLabel,
  writeReport,
  type CityMap,
  type ConfigDisruption,
  type RunReport,
  type RunStatusResponse,
} from '../api';
import { href } from '../router';
import { linePoints, niceMax } from '../lib/chart';
import { KIND_COLOUR, token, upsetColour } from '../lib/colour';
import { disruptionTitle } from '../lib/names';
import { placesById, signTiles } from '../lib/geometry';
import { NO_WEBGL_TEXT, NoWebGL } from '../lib/town3d';
import { PALETTE } from '../lib/town3d/palette';
import { renderStill } from '../lib/town3d/still';
import { useSize } from '../lib/useSize';
import { madeText, strengthWord, indexText } from '../lib/words';
import { Icon, SIGN, SignIcon } from '../ui/Icons';
import { ErrText, Note } from '../ui/kit';
import '../styles/report.css';

/** Streets drawn on the map and listed in the table. */
const TOP_STREETS = 6;

const one = (v: number) => (Math.round(v * 10) / 10).toFixed(1);

/** The town with the most impacted streets drawn over their roads in the upset colour, numbered as in the table. */
function StreetMap({ map, streets, signs }: { map: CityMap; streets: RunReport['streets']; signs: ConfigDisruption[] }) {
  const box = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [noGL, setNoGL] = useState(false);
  const { w } = useSize(() => box.current);
  const h = w ? (w * map.height) / map.width : 0;
  // keyed on content: the page hands over new but equal lists on every render (and polls while the analysis is written)
  const key = JSON.stringify([streets, signs]);
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !w) return;
    delete canvas.dataset.ready;
    const places = placesById(map);
    const named = streets.map((s) => ({ tiles: map.streets?.find((m) => m.name === s.name)?.tiles ?? [], colour: upsetColour(Math.max(0.3, s.upset / s.residents)) }));
    let still: ReturnType<typeof renderStill>;
    try {
      still = renderStill(
      map,
      { streets: named, signs: signs.map((d) => ({ tiles: signTiles(d, places), kind: d.kind, state: 'on' as const })) },
      w,
      h,
      2, // sharp on paper too
      6,
      PALETTE.paper, // printed: light paper round the town, not the screen's dark ground
      );
    } catch (e) {
      if (!(e instanceof NoWebGL)) throw e;
      setNoGL(true);
      return;
    }
    setNoGL(false);
    const { image, project } = still;
    canvas.width = image.width;
    canvas.height = image.height;
    const ctx = canvas.getContext('2d')!;
    ctx.drawImage(image, 0, 0);
    ctx.scale(2, 2);
    // a number on each street's tile nearest its middle, as in the table
    const r = Math.max(8, (w / map.width) * 0.62);
    ctx.font = `500 ${Math.round(r * 1.05)}px "Public Sans"`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    named.forEach(({ tiles }, i) => {
      if (!tiles.length) return;
      const pts = tiles.map(project);
      const [cx, cy] = pts.reduce((a, b) => [a[0] + b[0] / pts.length, a[1] + b[1] / pts.length], [0, 0]);
      const [x, y] = pts.reduce((a, b) => (Math.hypot(b[0] - cx, b[1] - cy) < Math.hypot(a[0] - cx, a[1] - cy) ? b : a));
      ctx.fillStyle = '#1e2b24';
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#fff';
      ctx.fillText(String(i + 1), x, y + 0.5);
    });
    canvas.dataset.ready = '1';
  }, [map, key, w, h]); // eslint-disable-line react-hooks/exhaustive-deps
  const label = `Map of the town with the ${streets.length} most impacted streets drawn and numbered: ${streets.map((s, i) => `${i + 1}, ${s.name}`).join('; ')}.`;
  return (
    <div className="rmap" ref={box} style={{ aspectRatio: `${map.width} / ${map.height}` }}>
      <canvas ref={canvasRef} role="img" aria-label={label} hidden={noGL} />
      {noGL && <p className="hintsign bad">{NO_WEBGL_TEXT}</p>}
    </div>
  );
}

/** The disruption index over the whole run, with each disruption's days shaded in its kind's colour. */
function IndexChart({ values, nTicks, disruptions }: { values: number[]; nTicks: number; disruptions: RunReport['disruptions'] }) {
  const box = useRef<HTMLDivElement>(null);
  const { w } = useSize(() => box.current, 480);
  const H = 150;
  const L = 30;
  const R = 8;
  const TOP = 8;
  const BOTTOM = 22;
  const top = Math.max(0, ...values);
  const max = niceMax(top);
  const x = (t: number) => L + (t / nTicks) * (w - L - R);
  const y = (v: number) => TOP + (1 - v / max) * (H - TOP - BOTTOM);
  const ink = token('--map-ink');
  const days = Math.ceil(daysOf(nTicks));
  const marks = [...new Set([1, Math.round((days + 1) / 2), days])];
  const pts = linePoints(values, x, y);
  const peak = values.indexOf(top);
  return (
    <div className="rchart" ref={box}>
      <svg
        width={w}
        height={H}
        viewBox={`0 0 ${w} ${H}`}
        role="img"
        aria-label={`Whole-town upset over ${days} days, peaking at ${indexText(top)} of 10 on ${tickLabel(Math.max(0, peak)).toLowerCase()}. Shaded: the days each disruption was up.`}
      >
        {disruptions.map((d) => (
          <rect key={d.disruption_id} x={x(d.start_tick)} y={TOP} width={x(d.end_tick + 1) - x(d.start_tick)} height={H - TOP - BOTTOM} fill={token(KIND_COLOUR[d.kind])} opacity={0.16} />
        ))}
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
            <text key={d} x={last ? x(nTicks) : x((d - 1) * 4)} y={H - 6} textAnchor={i === 0 ? 'start' : last ? 'end' : 'middle'} className="axis">
              Day {d}
            </text>
          );
        })}
        {values.length > 0 && (
          <>
            <polyline className="trace" points={pts} fill="none" stroke={ink} strokeWidth={1.6} strokeLinejoin="round" />
            <circle cx={x(peak + 0.5)} cy={y(top)} r={4} fill={token('--color-sheet')} stroke={ink} strokeWidth={2} />
          </>
        )}
      </svg>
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

/** A finished run as a one-page report: counted facts, the most impacted streets, what residents thought and how feasible each disruption looks. */
export default function ReportPage({ runId }: { runId: string }) {
  const [run, setRun] = useState<RunStatusResponse | null>(null);
  const [map, setMap] = useState<CityMap | null>(null);
  const [rep, setRep] = useState<RunReport | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [writing, setWriting] = useState(false);
  const asked = useRef(false);
  const mounted = useRef(true);
  useEffect(() => () => void (mounted.current = false), []);
  const [index, setIndex] = useState<number[]>([]);
  const [picked, setPicked] = useState<number | null>(null);

  useEffect(() => {
    let live = true;
    Promise.all([fetchRun(runId), fetchReport(runId), fetchIndex(runId)])
      .then(async ([r, report, series]) => {
        const m = await fetchMapFor(r.config);
        if (!live) return;
        const values: number[] = [];
        for (const [t, v] of series.all) values[t] = v;
        setRun(r);
        setRep(report);
        setMap(m);
        setIndex(values);
      })
      .catch((e: unknown) => live && setError(e instanceof Error ? plainError(e.message) : 'The report could not be loaded.'));
    return () => {
      live = false;
    };
  }, [runId]);

  useEffect(() => {
    if (run) document.title = `Run report: ${runLabel(run)} · PreWorks`;
  }, [run]);

  const write = async (retry = false) => {
    setWriting(true);
    try {
      const r = await writeReport(runId, retry);
      if (mounted.current) setRep(r);
    } catch (e) {
      if (mounted.current) setRep((r) => r && { ...r, analysis_state: 'failed', note: e instanceof Error ? plainError(e.message) : 'The written analysis could not be made.' });
    } finally {
      if (mounted.current) setWriting(false);
    }
  };

  // A live run's analysis is written on its own. If nothing has started it yet, ask once; while it is being written, check every 3 seconds.
  const state = rep?.analysis_state;
  useEffect(() => {
    if (state === 'can_write' && !asked.current) {
      asked.current = true;
      void write();
    }
    if (state !== 'writing') return;
    let live = true;
    const timer = window.setInterval(() => {
      fetchReport(runId)
        .then((r) => live && setRep(r))
        .catch(() => undefined);
    }, 3000);
    return () => {
      live = false;
      window.clearInterval(timer);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [state, runId]);

  const configOf = useMemo(() => new Map((run?.config.disruptions ?? []).map((d, i) => [d.disruption_id ?? i, d as ConfigDisruption])), [run]);

  if (error)
    return (
      <div className="page">
        <div className="state">
          <h2>This report can’t be shown</h2>
          <p>{error}</p>
          <a className="btn" href={href({ name: 'run', id: runId })}>
            <Icon name="back" small />
            Back to the viewer
          </a>
        </div>
      </div>
    );
  if (!run || !rep || !map)
    return (
      <div className="page" aria-busy="true">
        <p className="sr" role="status">
          Loading the report…
        </p>
      </div>
    );

  const a = rep.analysis;
  // A street where nobody got upset is not "impacted", so it is not ranked.
  const streets = rep.streets.filter((s) => s.upset > 0).slice(0, TOP_STREETS);
  // Near residents all have a home street, so the streets plus those further away are everyone ever upset.
  const everUpset = rep.streets.length ? rep.streets.reduce((n, s) => n + s.upset, 0) + rep.upset_further : null;
  // The top three streets' voices; a street picked lower in the table takes the third place.
  const voiceAt = [0, 1, 2].filter((i) => i < streets.length);
  if (picked !== null && picked > 2) voiceAt[voiceAt.length - 1] = picked;
  const voices = voiceAt.filter((i) => streets[i].quote);
  const byStart = [...rep.disruptions].sort((x, y) => x.start_tick - y.start_tick || x.disruption_id - y.disruption_id);
  const ratings = new Map((a?.feasibility ?? []).map((r) => [r.disruption_id, r]));
  const overall = a && a.feasibility.length ? a.feasibility.reduce((s, r) => s + r.rating, 0) / a.feasibility.length : null;
  const decider = run.decider === 'live' ? `AI model ${run.model ?? ''}`.trim() : DECIDER_LABELS[run.decider];
  const setup = [
    `${daysOf(run.n_ticks)} days`,
    `${rep.residents} residents`,
    `${rep.disruptions.length} disruption${rep.disruptions.length === 1 ? '' : 's'}`,
    decider,
    `seed ${run.config.seed ?? '?'}`,
    madeText(run.created_at),
  ];
  // the street hit hardest, which the number cards below do not already say
  const top = rep.streets[0];
  // one upset home is not a street "hit hardest"
  const plainHeadline = top && top.upset >= 2 ? `Hit hardest: ${top.name}, ${top.upset} of ${top.residents} residents living there upset` : null;
  const signs = byStart.flatMap((d) => configOf.get(d.disruption_id) ?? []);
  const titleOf = (id: number) => {
    const d = configOf.get(id);
    const r = rep.disruptions.find((x) => x.disruption_id === id);
    const title = d ? disruptionTitle(map, d) : null;
    if (title && title !== KIND_LABELS[d!.kind]) return title;
    const kind = KIND_LABELS[r?.kind ?? 'roadblock'];
    return r?.where ? `${kind} near ${r.where}` : kind;
  };

  return (
    <div className="page report">
      <article className="sheet">
      <header className="rhead">
        <div className="rtitle">
          <h1>{runLabel(run)}</h1>
          <p className="setup">
            <Facts parts={setup} />
          </p>
          {plainHeadline && <p className="headline">{plainHeadline}</p>}
        </div>
        <div className="ractions noprint">
          <a className="btn quiet" href={href({ name: 'run', id: runId })}>
            <Icon name="back" small />
            Back to the viewer
          </a>
          <button type="button" className="btn primary" onClick={() => window.print()}>
            <Icon name="print" small />
            Print or save as PDF
          </button>
        </div>
      </header>

      <section className="tiles" aria-label="The run in four numbers">
        <div className="tile">
          <h2>Disruption index</h2>
          <p className="big num">
            {indexText(rep.hit_index)}
            <small>of 10</small>
          </p>
          <p className="sub">
            {rep.hit_residents === 0
              ? 'No disruption reached any resident, so this is everyday traffic alone.'
              : `How upset the ${rep.hit_residents} of ${rep.residents} residents they reached were while the disruptions were up, starting from everyday traffic (${indexText(rep.everyday_index)}).`}{' '}
            Whole-town peak {indexText(rep.peak_index)} on {tickLabel(rep.peak_tick).toLowerCase()}
          </p>
        </div>
        <div className="tile">
          <h2>Residents upset</h2>
          <p className="big num">
            {rep.upset_at_peak}
            <small>of {rep.residents}</small>
          </p>
          <p className="sub">
            At the worst moment, day {dayOf(rep.peak_tick)}
            {everUpset !== null && `; ${everUpset} were upset at some point in the run`}
          </p>
        </div>
        <div className="tile">
          <h2>Time lost in traffic</h2>
          {rep.lost_disrupted === null ? (
            <p className="big num">–</p>
          ) : (
            <p className="big num">
              {one(rep.lost_disrupted)}
              <small>steps lost per resident a day</small>
            </p>
          )}
          <p className="sub">
            {rep.lost_disrupted === null
              ? 'No day had a disruption'
              : rep.lost_undisrupted === null
                ? 'Every day had a disruption'
                : `On days with a disruption, against ${one(rep.lost_undisrupted)} on days without`}
          </p>
        </div>
        {overall !== null && (
          <div className="tile">
            <h2>Overall feasibility</h2>
            <p className="big num">
              {one(overall)}
              <small>of 5</small>
            </p>
            <p className="sub">{`Average over ${a!.feasibility.length} disruption${a!.feasibility.length === 1 ? '' : 's'}`}</p>
          </div>
        )}
      </section>

      <section className="rsec ranalysis" aria-labelledby="analysis-h">
        <h2 id="analysis-h">Written analysis</h2>
        {a ? (
          <>
            <p className="ahead">{a.headline}</p>
            <div className="acols">
              <div>
                <h3>What residents thought</h3>
                <p className="summary">{a.summary}</p>
                <h3>Suggestions</h3>
                <ol className="suggest">
                  {a.suggestions.map((s) => (
                    <li key={s}>{s}</li>
                  ))}
                </ol>
              </div>
              <div>
                <h3>Feasibility by disruption</h3>
                <ul className="feaslist">
                  {byStart.map((d) => {
                    const r = ratings.get(d.disruption_id);
                    return (
                      <li key={d.disruption_id}>
                        <span className="dname">
                          <SignIcon name={SIGN[d.kind]} />
                          <b>{titleOf(d.disruption_id)}</b>
                        </span>
                        {r && (
                          <>
                            <span className="rating" aria-label={`${r.rating} of 5`}>
                              <Pips n={r.rating} />
                              <span className="num">{r.rating} of 5</span>
                            </span>
                            <p className="why">{r.reason}</p>
                          </>
                        )}
                      </li>
                    );
                  })}
                </ul>
                <p className="tiny">5 means go ahead as planned, 1 means rethink it.</p>
              </div>
            </div>
            <p className="tiny">Written by {a.model} from the figures on this page and the residents’ own words.</p>
          </>
        ) : rep.analysis_state === 'can_write' || rep.analysis_state === 'writing' ? (
          <div className="write noprint">
            <p className="busy">Writing the analysis…</p>
          </div>
        ) : rep.analysis_state === 'failed' ? (
          <div className="write">
            <Note warn>
              <ErrText what={rep.note ?? 'The written analysis could not be made.'} />
            </Note>
            <button type="button" className={writing ? 'btn busy noprint' : 'btn noprint'} disabled={writing} onClick={() => void write(true)}>
              {writing ? 'Writing the analysis…' : 'Try again'}
            </button>
          </div>
        ) : (
          <Note>{rep.note}</Note>
        )}
      </section>

      <div className="rcols">
        <section className="rsec" aria-labelledby="streets-h">
          <h2 id="streets-h">Most impacted streets</h2>
          <p className="lede">Ranked by how many of the residents living on each street got upset. A home counts for the nearest named street.</p>
          {streets.length ? (
            <>
              <StreetMap map={map} streets={streets} signs={signs} />
              <table className="data streets">
                <thead>
                  <tr>
                    <th className="n">#</th>
                    <th>Street</th>
                    <th>Residents upset</th>
                  </tr>
                </thead>
                <tbody>
                  {streets.map((s, i) => (
                    <tr key={s.name} className={picked === i ? 'on' : undefined}>
                      <td className="n">{i + 1}</td>
                      <td>
                        {s.quote ? (
                          <button type="button" className="pick" aria-pressed={picked === i} onClick={() => setPicked(picked === i ? null : i)}>
                            {s.name}
                          </button>
                        ) : (
                          <b>{s.name}</b>
                        )}
                      </td>
                      <td>
                        <span className="share">
                          <span className="bar" aria-hidden="true">
                            <i style={{ width: `${(100 * s.upset) / s.residents}%`, background: upsetColour(Math.max(0.3, s.upset / s.residents)) }} />
                          </span>
                          <span className="num">
                            {s.upset} of {s.residents} upset
                          </span>
                        </span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {rep.upset_further > 0 && (
                <p className="subtle">
                  Only homes within reach of a disruption are ranked. {rep.upset_further} more{' '}
                  {rep.upset_further === 1 ? 'resident was' : 'residents were'} upset from further away, by their work or their
                  trips.
                </p>
              )}
            </>
          ) : rep.streets.length ? (
            <p className="subtle">
              Nobody living near a disruption got upset.
              {rep.upset_further > 0 &&
                ` ${rep.upset_further} ${rep.upset_further === 1 ? 'resident was' : 'residents were'} upset from further away, by their work or their trips.`}
            </p>
          ) : (
            <p className="subtle">This run’s town has no street names, so streets can’t be ranked.</p>
          )}
        </section>

        <div className="rside">
          {voices.length > 0 && (
            <section className="rsec" aria-labelledby="voices-h">
              <h2 id="voices-h">One voice per street</h2>
              <p className="lede">The most upset resident who spoke on each top street, at their most upset moment. Pick a street in the table to see its quote.</p>
              {voices.map((i) => {
                const q = streets[i].quote!;
                return (
                  <figure key={streets[i].name} className={picked === i ? 'quote on' : 'quote'}>
                    <blockquote className="voice">“{plainRefs(q.text, map)}”</blockquote>
                    <figcaption className="tiny">
                      <Facts parts={[`${i + 1}. ${streets[i].name}`, `Resident ${q.agent_id}`, tickLabel(q.tick)]} />
                    </figcaption>
                  </figure>
                );
              })}
            </section>
          )}
          <section className="rsec" aria-labelledby="index-h">
            <h2 id="index-h">Whole-town upset over {Math.ceil(daysOf(run.n_ticks))} days</h2>
            <p className="lede">How upset the whole town was each quarter-day, out of 10. Shaded: the days a disruption was up.</p>
            <IndexChart values={index} nTicks={run.n_ticks} disruptions={rep.disruptions} />
          </section>
        </div>
      </div>

      <section className="rsec" aria-labelledby="feas-h">
        <h2 id="feas-h">Disruptions</h2>
        <div className="tablewrap">
          <table className="data feas">
            <thead>
              <tr>
                <th>Disruption</th>
                <th>When</th>
                <th className="n">Reached</th>
                <th className="n">Upset</th>
              </tr>
            </thead>
            <tbody>
              {byStart.map((d) => (
                <tr key={d.disruption_id}>
                  <td>
                    <span className="dname">
                      <SignIcon name={SIGN[d.kind]} />
                      <span>
                        <b>{titleOf(d.disruption_id)}</b>
                        <Facts className="tiny" parts={[KIND_LABELS[d.kind], strengthWord(d.severity)]} />
                      </span>
                    </span>
                  </td>
                  <td className="num">
                    {dayOf(d.start_tick) === dayOf(d.end_tick) ? `Day ${dayOf(d.start_tick)}` : `Day ${dayOf(d.start_tick)} to ${dayOf(d.end_tick)}`}
                  </td>
                  <td className="n">{d.reached}</td>
                  <td className="n">
                    {d.upset_nearby} of {d.reached}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="tiny foot">
          <Facts
            parts={[
              residentsLabel(run.config),
              'Reached: home, work or usual shops within reach of the disruption',
              'upset means 5 or more out of 10',
            ]}
          />
        </p>
      </section>
      </article>
    </div>
  );
}
