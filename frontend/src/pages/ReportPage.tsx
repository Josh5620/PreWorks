import { useEffect, useMemo, useRef, useState } from 'react';
import {
  DECIDER_LABELS,
  KIND_LABELS,
  fetchMapFor,
  fetchReport,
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
import { upsetColour } from '../lib/colour';
import { disruptionTitle } from '../lib/names';
import { roadNeighbours } from '../lib/roads';
import { drawTown, fitView, palette } from '../lib/town';
import { facts, madeText } from '../lib/words';
import { Icon, SIGN, SignIcon } from '../ui/Icons';
import { ErrText, Note } from '../ui/kit';
import '../styles/report.css';

/** Streets drawn on the map and listed in the table. */
const TOP_STREETS = 6;

const day = (tick: number) => Math.floor(tick / 4) + 1;
const one = (v: number) => (Math.round(v * 10) / 10).toFixed(1);

/** The town with the most impacted streets drawn over their roads in the upset colour, numbered as in the table. */
function StreetMap({ map, streets }: { map: CityMap; streets: RunReport['streets'] }) {
  const box = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const [w, setW] = useState(0);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setW(el.clientWidth));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  const h = w ? (w * map.height) / map.width : 0;
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !w) return;
    const dpr = Math.max(2, window.devicePixelRatio || 1); // sharp on paper too
    canvas.width = Math.round(w * dpr);
    canvas.height = Math.round(h * dpr);
    const ctx = canvas.getContext('2d')!;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    const v = fitView(map, w, h, { top: 6, right: 6, bottom: 6, left: 6 });
    drawTown(ctx, map, v, w, h, palette());
    const at = (t: number): [number, number] => [v.ox + ((t % map.width) + 0.5) * v.ts, v.oy + (Math.floor(t / map.width) + 0.5) * v.ts];
    const tags: [number, number, number][] = [];
    streets.forEach((s, i) => {
      const tiles = map.streets?.find((m) => m.name === s.name)?.tiles ?? [];
      const own = new Set(tiles);
      ctx.save();
      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.lineWidth = v.ts * 0.62;
      ctx.strokeStyle = upsetColour(Math.max(0.3, s.upset / s.residents));
      ctx.beginPath();
      for (const t of tiles) {
        const links = roadNeighbours(map, t).filter((n) => own.has(n) && n > t);
        for (const n of links) {
          ctx.moveTo(...at(t));
          ctx.lineTo(...at(n));
        }
        if (!roadNeighbours(map, t).some((n) => own.has(n))) {
          ctx.moveTo(...at(t));
          ctx.lineTo(...at(t));
        }
      }
      ctx.stroke();
      ctx.restore();
      if (tiles.length) {
        const [cx, cy] = tiles.map(at).reduce((a, b) => [a[0] + b[0] / tiles.length, a[1] + b[1] / tiles.length], [0, 0]);
        const near = tiles.map(at).reduce((a, b) => (Math.hypot(b[0] - cx, b[1] - cy) < Math.hypot(a[0] - cx, a[1] - cy) ? b : a));
        tags.push([near[0], near[1], i + 1]);
      }
    });
    const r = Math.max(8, v.ts * 0.62);
    ctx.font = `600 ${Math.round(r * 1.05)}px "Public Sans"`;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (const [x, y, n] of tags) {
      ctx.fillStyle = '#1e2b24';
      ctx.beginPath();
      ctx.arc(x, y, r, 0, Math.PI * 2);
      ctx.fill();
      ctx.fillStyle = '#fff';
      ctx.fillText(String(n), x, y + 0.5);
    }
  }, [map, streets, w, h]);
  const label = `Map of the town with the ${streets.length} most impacted streets drawn and numbered: ${streets.map((s, i) => `${i + 1}, ${s.name}`).join('; ')}.`;
  return (
    <div className="rmap" ref={box} style={{ aspectRatio: `${map.width} / ${map.height}` }}>
      <canvas ref={canvasRef} role="img" aria-label={label} />
    </div>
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

  useEffect(() => {
    let live = true;
    Promise.all([fetchRun(runId), fetchReport(runId)])
      .then(async ([r, report]) => {
        const m = await fetchMapFor(r.config);
        if (!live) return;
        setRun(r);
        setRep(report);
        setMap(m);
      })
      .catch((e: unknown) => live && setError(e instanceof Error ? plainError(e.message) : 'The report could not be loaded.'));
    return () => {
      live = false;
    };
  }, [runId]);

  useEffect(() => {
    if (run) document.title = `Run report: ${runLabel(run)} · Agent sandbox`;
  }, [run]);

  const write = async () => {
    setWriting(true);
    try {
      setRep(await writeReport(runId));
    } catch (e) {
      setRep((r) => r && { ...r, analysis_state: 'failed', note: e instanceof Error ? plainError(e.message) : 'The written analysis could not be made.' });
    } finally {
      setWriting(false);
    }
  };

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
  const streets = rep.streets.slice(0, TOP_STREETS);
  const quote = rep.quotes[0];
  const ratings = new Map((a?.feasibility ?? []).map((r) => [r.disruption_id, r]));
  const overall = a && a.feasibility.length ? a.feasibility.reduce((s, r) => s + r.rating, 0) / a.feasibility.length : null;
  const decider = run.decider === 'live' ? `AI model ${run.model ?? ''}`.trim() : DECIDER_LABELS[run.decider];
  const setup = facts([
    `${run.n_ticks / 4} days`,
    `${rep.residents} residents`,
    `${rep.disruptions.length} disruption${rep.disruptions.length === 1 ? '' : 's'}`,
    decider,
    `seed ${run.config.seed ?? '?'}`,
    madeText(run.created_at),
  ]);
  const plainHeadline = `${rep.upset_at_peak} of ${rep.residents} residents were upset at the worst moment, ${tickLabel(rep.peak_tick).toLowerCase()}.`;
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
          <p className="setup">{setup}</p>
          <p className="headline">{a ? a.headline : plainHeadline}</p>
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
            {Math.round(rep.mean_index)}
            <small>average of 100</small>
          </p>
          <p className="sub">
            Peak {Math.round(rep.peak_index)} on {tickLabel(rep.peak_tick).toLowerCase()}
          </p>
        </div>
        <div className="tile">
          <h2>Residents upset</h2>
          <p className="big num">
            {rep.upset_at_peak}
            <small>of {rep.residents}</small>
          </p>
          <p className="sub">At the worst moment, day {day(rep.peak_tick)}</p>
        </div>
        <div className="tile">
          <h2>Time lost in traffic</h2>
          {rep.lost_disrupted === null ? (
            <p className="big num">–</p>
          ) : (
            <p className="big num">
              {one(rep.lost_disrupted)}
              <small>steps a day each</small>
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
        <div className="tile">
          <h2>Overall feasibility</h2>
          {overall === null ? (
            <p className="big num">–</p>
          ) : (
            <p className="big num">
              {one(overall)}
              <small>of 5</small>
            </p>
          )}
          <p className="sub">{overall === null ? 'Comes with the written analysis' : `Average over ${a!.feasibility.length} disruption${a!.feasibility.length === 1 ? '' : 's'}`}</p>
        </div>
      </section>

      <div className="rcols">
        <section className="rsec" aria-labelledby="streets-h">
          <h2 id="streets-h">Most impacted streets</h2>
          <p className="lede">Ranked by how many of the residents living on each street got upset. A home counts for the nearest named street.</p>
          {streets.length ? (
            <>
              <StreetMap map={map} streets={streets} />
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
                    <tr key={s.name}>
                      <td className="n">{i + 1}</td>
                      <td>
                        <b>{s.name}</b>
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
            </>
          ) : (
            <p className="subtle">This run’s town has no street names, so streets can’t be ranked.</p>
          )}
        </section>

        <section className="rsec" aria-labelledby="thought-h">
          <h2 id="thought-h">What residents thought</h2>
          {a ? (
            <p className="summary">{a.summary}</p>
          ) : rep.analysis_state === 'can_write' ? (
            <div className="write noprint">
              <p>A short written analysis of these figures and of what residents said: a summary, three suggestions and a feasibility rating for each disruption.</p>
              <button type="button" className={writing ? 'btn primary busy' : 'btn primary'} disabled={writing} onClick={() => void write()}>
                {writing ? 'Writing the analysis…' : 'Write the analysis'}
              </button>
              <p className="tiny">Writing the analysis makes one AI call (about 1-2 cents).</p>
            </div>
          ) : rep.analysis_state === 'failed' ? (
            <div className="write">
              <Note warn>
                <ErrText what={rep.note ?? 'The written analysis could not be made.'} />
              </Note>
              <button type="button" className={writing ? 'btn busy noprint' : 'btn noprint'} disabled={writing} onClick={() => void write()}>
                {writing ? 'Writing the analysis…' : 'Try again'}
              </button>
              <p className="tiny noprint">Writing the analysis makes one AI call (about 1-2 cents).</p>
            </div>
          ) : (
            <Note>{rep.note}</Note>
          )}

          {quote && (
            <figure className="quote">
              <blockquote className="voice">“{plainRefs(quote.text, map)}”</blockquote>
              <figcaption className="tiny">
                {facts([`Resident ${quote.agent_id}`, ...(quote.street ? [quote.street] : []), tickLabel(quote.tick)])}
              </figcaption>
            </figure>
          )}

          {a && (
            <>
              <h3>Suggestions</h3>
              <ol className="suggest">
                {a.suggestions.map((s) => (
                  <li key={s}>{s}</li>
                ))}
              </ol>
              <p className="tiny">
                Written by {a.model} from the figures on this page and the residents’ own words.
              </p>
            </>
          )}
        </section>
      </div>

      <section className="rsec" aria-labelledby="feas-h">
        <h2 id="feas-h">{a ? 'Feasibility by disruption' : 'Disruptions'}</h2>
        <div className="tablewrap">
          <table className="data feas">
            <thead>
              <tr>
                <th>Disruption</th>
                <th>When</th>
                <th className="n">Residents reached</th>
                <th className="n">Upset nearby</th>
                {a && <th>Feasibility</th>}
                {a && <th>Why</th>}
              </tr>
            </thead>
            <tbody>
              {rep.disruptions.map((d) => {
                const r = ratings.get(d.disruption_id);
                return (
                  <tr key={d.disruption_id}>
                    <td>
                      <span className="dname">
                        <SignIcon name={SIGN[d.kind]} />
                        <span>
                          <b>{titleOf(d.disruption_id)}</b>
                          <span className="tiny">{facts([KIND_LABELS[d.kind], `strength ${d.severity}`])}</span>
                        </span>
                      </span>
                    </td>
                    <td className="num">
                      {day(d.start_tick) === day(d.end_tick) ? `Day ${day(d.start_tick)}` : `Day ${day(d.start_tick)} to ${day(d.end_tick)}`}
                    </td>
                    <td className="n">{d.reached}</td>
                    <td className="n">
                      {d.upset_nearby} of {d.reached}
                    </td>
                    {a && (
                      <td>
                        {r && (
                          <span className="rating" aria-label={`${r.rating} of 5`}>
                            <Pips n={r.rating} />
                            <span className="num">{r.rating} of 5</span>
                          </span>
                        )}
                      </td>
                    )}
                    {a && <td className="why">{r?.reason}</td>}
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="tiny foot">
          {facts([
            residentsLabel(run.config),
            'upset means 5 or more out of 10',
            ...(a ? ['feasibility: 5 means go ahead as planned, 1 means rethink it'] : []),
          ])}
        </p>
      </section>
      </article>
    </div>
  );
}
