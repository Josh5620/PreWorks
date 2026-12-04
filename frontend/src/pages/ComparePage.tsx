import { useEffect, useMemo, useState } from 'react';
import {
  DECIDER_LABELS,
  daysOf,
  isOldTown,
  layoutOf,
  compareRuns,
  listRuns,
  mapSeedOf,
  plainError,
  residentsLabel,
  runLabel,
  tickLabel,
  type CompareRun,
  type ConfigDisruption,
  type RunListItem,
  type RunStatusResponse,
} from '../api';
import { href } from '../router';
import { RUN_SLOTS, token } from '../lib/colour';
import { useHealth } from '../lib/health';
import { useWorstMoment } from '../lib/peek';
import { Icon } from '../ui/Icons';
import MiniTown from '../ui/MiniTown';
import { ErrText, Note, Switch } from '../ui/kit';
import { useToast } from '../ui/toast';
import CompareChart from '../compare/CompareChart';
import '../styles/compare.css';
import { indexText } from '../lib/words';

const MAX = RUN_SLOTS.length;
/** Indexes closer than this read the same at one decimal place. */
const TIE = 0.05;

/** Why a run can't be compared, or null if it can. */
function whyNot(r: RunListItem): string | null {
  if (r.status === 'running' || r.status === 'pending') return 'Still running.';
  if (r.status === 'stopped') return 'Stopped early, so it can’t be compared.';
  if (r.status === 'failed') return 'It failed, so it can’t be compared.';
  if (r.invalid) return 'More than 2% of AI replies were lost.';
  return null;
}

const asRun = (c: CompareRun) => c.run as RunStatusResponse;
/** A run made before 2 Dec 2026 uses the older upset rules: its record has no "tuning". */
const oldRules = (config: Record<string, unknown>) => !('tuning' in config);
const deciderWord = (r: RunStatusResponse) => (r.decider === 'none' ? 'Distance rule' : DECIDER_LABELS[r.decider]);

function LineKey({ slot }: { slot: number }) {
  const s = RUN_SLOTS[slot];
  return (
    <span className="key" aria-hidden="true">
      <svg viewBox="0 0 34 12">
        <line x1="1" y1="6" x2="33" y2="6" stroke={token(s.colour)} strokeWidth="2.5" strokeDasharray={s.dash || undefined} strokeLinecap="round" />
      </svg>
    </span>
  );
}

/** One run's town at its worst moment, with the line key and the number. */
function TownCard({ c, slot }: { c: CompareRun; slot: number }) {
  const r = asRun(c);
  const peak = c.summary.all.peak_tick;
  const moment = useWorstMoment(r.run_id, r.config, peak);
  const label = runLabel(r);
  return (
    <div className={`town s${slot + 1}`}>
      <h3>
        <LineKey slot={slot} />
        <span>{label}</span>
      </h3>
      <p className="fig">
        <span className="lab">Disruption index</span>
        <b className="num">{c.hit_index.toFixed(1)}</b>
        <span className="unit">of 10</span>
      </p>
      {moment === 'failed' ? (
        <p className="err" role="alert">
          <Icon name="alert" small />
          <span>
            <ErrText what="Couldn’t load this run’s town." fix="Check the simulator is running, then pick the runs again." />
          </span>
        </p>
      ) : moment ? (
        <MiniTown moment={moment} disruptions={r.config.disruptions ?? []} label={`The town at the worst moment of ${label}, ${tickLabel(peak)}`} />
      ) : (
        <div className="minitown loading" />
      )}
      <p className="cap">
        <span>Worst: {tickLabel(peak)}</span>
        <span className="num">{indexText(c.summary.all.peak)} of 10</span>
      </p>
    </div>
  );
}

/** The gap between two indexes as shown to one decimal, so the sentence and the table agree. */
const gapShown = (a: number, b: number) => Number(a.toFixed(1)) - Number(b.toFixed(1));

/** One sentence: which run was worse, by its disruption index. */
function verdict(runs: CompareRun[]): string {
  const order = [...runs].sort((a, b) => b.hit_index - a.hit_index);
  const hi = order[0];
  const lo = order[order.length - 1];
  const m = (c: CompareRun) => c.hit_index.toFixed(1);
  // Judge the gap on the indexes as shown, so the sentence never says "worse by 0.0 points".
  const d = gapShown(hi.hit_index, lo.hit_index);
  if (d < TIE) return `Overall, ${runs.length === 2 ? 'the two runs were' : 'the runs were all'} about the same, ${runs.length === 2 ? 'both ' : ''}at ${m(hi)}.`;
  if (runs.length === 2) return `Overall, ${runLabel(asRun(hi))} was worse by ${d.toFixed(1)} points, at ${m(hi)} against ${m(lo)}.`;
  return `Overall, ${runLabel(asRun(hi))} was the worst, at ${m(hi)}, ${d.toFixed(1)} points above ${runLabel(asRun(lo))} at ${m(lo)}.`;
}

/** The verdict as a reading: the gap between the highest and lowest index as shown,
 *  signed as a diff of the later-picked run against the earlier one, so worse reads + and bad. */
function lead(runs: CompareRun[]) {
  const order = [...runs].sort((a, b) => b.hit_index - a.hit_index);
  const hi = runs.indexOf(order[0]);
  const lo = runs.indexOf(order[order.length - 1]);
  const d = gapShown(order[0].hit_index, order[order.length - 1].hit_index);
  const up = hi > lo;
  return { d, up, a: up ? hi : lo, b: up ? lo : hi };
}

/** What else differs between the runs, besides their disruptions. */
function differences(runs: CompareRun[]): string[] {
  const rs = runs.map(asRun);
  const uniq = <T,>(f: (r: RunStatusResponse) => T) => [...new Set(rs.map(f))];
  const out: string[] = [];
  const seeds = uniq((r) => r.config.seed);
  if (seeds.length > 1) out.push(`different residents seeds (${seeds.join(' and ')}), so different people live in the town`);
  if (uniq((r) => `${layoutOf(r.config)}:${mapSeedOf(r.config)}:${r.config.map?.width}x${r.config.map?.height}`).length > 1) out.push('different towns');
  if (uniq((r) => r.n_ticks).length > 1) out.push('different lengths');
  if (uniq((r) => residentsLabel(r.config)).length > 1) out.push('residents from different sources');
  if (uniq((r) => r.decider).length > 1) out.push(`different deciders (${uniq(deciderWord).join(' and ')})`);
  return out;
}

/** The disruptions every run shares (kind and timing), or null if they differ. */
function shared(runs: CompareRun[]): ConfigDisruption[] | null {
  const of = (c: CompareRun) => asRun(c).config.disruptions ?? [];
  const keys = new Set(runs.map((c) => JSON.stringify(of(c).map((d) => [d.kind, d.start_tick, d.duration]))));
  return keys.size === 1 ? of(runs[0]) : null;
}

/** Compare: pick 2 to 4 finished runs and see their disruption index side by side. */
export default function ComparePage({ initial }: { initial: string[] }) {
  const say = useToast();
  const { down } = useHealth();
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [listError, setListError] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>(initial.slice(0, MAX));
  const [result, setResult] = useState<CompareRun[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [q, setQ] = useState('');
  const [showOld, setShowOld] = useState(false);

  useEffect(() => {
    let gone = false;
    listRuns()
      .then((list) => {
        if (gone) return;
        setRuns(list);
        // Drop picks that can't be compared (a link may name a run that was stopped since).
        setPicked((p) => p.filter((id) => list.some((r) => r.run_id === id && !whyNot(r))));
      })
      .catch((e: Error) => !gone && setListError(plainError(e.message)));
    return () => {
      gone = true;
    };
  }, []);

  // Keep the address in step with the picks, so the page can be shared or reloaded.
  useEffect(() => {
    window.history.replaceState(null, '', href({ name: 'compare', runs: picked }));
  }, [picked]);

  const key = picked.join(',');
  useEffect(() => {
    if (picked.length < 2) {
      setResult(null);
      return;
    }
    let gone = false;
    setError(null);
    compareRuns(picked)
      .then((r) => !gone && setResult(r.runs))
      .catch((e: Error) => !gone && setError(plainError(e.message)));
    return () => {
      gone = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);

  const toggle = (id: string, on: boolean) => {
    if (on && picked.length >= MAX) {
      say(`You can compare up to ${MAX} runs. Untick one first.`);
      return;
    }
    setPicked(on ? [...picked, id] : picked.filter((x) => x !== id));
  };

  // Show the newest result only once it matches the picks, so colours never point at the wrong run.
  const shown = result && result.length === picked.length && result.every((c, i) => c.run.run_id === picked[i]) ? result : null;
  const diffs = useMemo(() => (shown ? differences(shown) : []), [shown]);
  const shade = useMemo(() => (shown ? shared(shown) : null), [shown]);

  return (
    <div className="page compare">
      <div className="pagehead">
        <h1>Compare runs</h1>
        <span className="count">{picked.length} picked</span>
      </div>
      {(down || listError) && (
        <div className="offline" role="alert">
          <Icon name="plug" />
          <div>
            <b>Can’t reach the simulator</b>
            <div className="subtle">Start the backend (see the README), then reload this page. Your runs are safe; they are stored on this computer.</div>
          </div>
        </div>
      )}
      <div className="cmp">
        <section className="card pick" aria-labelledby="pick-title">
          <header>
            <h2 id="pick-title">Runs to compare</h2>
            <span className="tiny">2 to {MAX}</span>
          </header>
          <div className="body">
            {runs === null ? (
              [0, 1, 2, 3].map((k) => <div key={k} className="item sk" aria-hidden="true" />)
            ) : runs.length === 0 ? (
              <p className="subtle">No runs yet. Make one in New run, then come back.</p>
            ) : (
              <>
              <label className="sr" htmlFor="cmp-search">
                Find a run by name
              </label>
              <input
                id="cmp-search"
                className="input search"
                type="search"
                placeholder="Find a run by name"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
              {runs.some((r) => isOldTown(r.config)) && <Switch on={showOld} onChange={setShowOld} label="Show older runs" />}
              {runs
                .filter(
                  (r) =>
                    picked.includes(r.run_id) ||
                    ((showOld || !isOldTown(r.config)) && runLabel(r).toLowerCase().includes(q.trim().toLowerCase())),
                )
                .map((r) => {
                const why = whyNot(r);
                const slot = picked.indexOf(r.run_id);
                return (
                  <div key={r.run_id} className={why ? 'item off' : slot >= 0 ? 'item on' : 'item'}>
                    <label className="check">
                      <input
                        type="checkbox"
                        checked={slot >= 0}
                        disabled={!!why}
                        aria-label={`Compare ${runLabel(r)}`}
                        aria-describedby={`why-${r.run_id}`}
                        onChange={(e) => toggle(r.run_id, e.target.checked)}
                      />
                    </label>
                    <span>
                      <b>
                        {runLabel(r)}
                        {isOldTown(r.config) && <span className="tag">old town</span>}
                        {oldRules(r.config) && <span className="tag">older rules</span>}
                      </b>
                      {why ? (
                        <span className="why" id={`why-${r.run_id}`}>
                          {why}
                        </span>
                      ) : (
                        <span className="m" id={`why-${r.run_id}`}>
                          <span>{deciderWord(r)}</span>
                          <span>residents seed {r.config.seed ?? '?'}</span>
                          <span>{daysOf(r.n_ticks)} days</span>
                        </span>
                      )}
                    </span>
                    {slot >= 0 ? <LineKey slot={slot} /> : <span />}
                  </div>
                );
              })}
              </>
            )}
          </div>
        </section>

        <div className="main">
          {picked.length < 2 ? (
            <section className="card">
              <div className="state">
                <h2>Pick at least two finished runs</h2>
                <p>Tick runs on the left. Each one gets its own colour and line style on the chart.</p>
              </div>
            </section>
          ) : error ? (
            <section className="card">
              <div className="state">
                <h2>These runs can’t be compared</h2>
                <p>{error}</p>
              </div>
            </section>
          ) : !shown ? (
            <section className="card">
              <div className="state" aria-busy="true">
                <span className="progress wait" aria-hidden="true">
                  <i style={{ ['--p' as string]: '100%' }} />
                </span>
                <p role="status">Comparing…</p>
              </div>
            </section>
          ) : (
            <>
              <section className="verdict" aria-label="Verdict">
                <span className="lab">Disruption index: how upset the residents it reached were while it was up, starting from everyday traffic</span>
                {(() => {
                  const g = lead(shown);
                  const same = g.d < TIE;
                  return (
                    <div className={same ? 'gap same' : g.up ? 'gap bad' : 'gap ok'}>
                      <b className="reading">{same ? '0.0' : `${g.up ? '+' : '−'}${g.d.toFixed(1)}`}</b>
                      <span className="unit">points</span>
                      <span className="pair">
                        <span className="who">
                          <LineKey slot={g.a} />
                          <span>{runLabel(asRun(shown[g.a]))}</span>
                        </span>
                        <span>against</span>
                        <span className="who">
                          <LineKey slot={g.b} />
                          <span>{runLabel(asRun(shown[g.b]))}</span>
                        </span>
                      </span>
                    </div>
                  );
                })()}
                <p>{verdict(shown)}</p>
                <span className="sub">The index runs from 0 to 10. The chart shows the whole town each quarter-day.</span>
                {new Set(shown.map((c) => oldRules(asRun(c).config))).size > 1 && (
                  <span className="sub">
                    Some of these runs use the upset rules from before 2 December 2026, which read lower, so part of the gap comes from the rules, not the plans.
                  </span>
                )}
                <span className="go">
                  <a className="btn" href={href({ name: 'compareReport', runs: picked })}>
                    <Icon name="report" small />
                    Comparison report
                  </a>
                </span>
              </section>
              {diffs.length > 0 && (
                <Note warn>
                  <b>These runs differ in more than their disruptions.</b> They use {diffs.join('; ')}. Part of the gap may come from that, not from the disruptions.
                </Note>
              )}
              <Note>Before trusting a small difference, repeat each run with two or three other residents seeds and compare again.</Note>
              <section className="towns" aria-labelledby="towns-title">
                <h2 id="towns-title">The towns at their worst moments</h2>
                <div className="grid" style={{ ['--n' as string]: shown.length }}>
                  {shown.map((c, i) => (
                    <TownCard key={c.run.run_id} c={c} slot={i} />
                  ))}
                </div>
              </section>
              <section className="card chartcard" aria-labelledby="chart-title">
                <header>
                  <h2 id="chart-title">Whole-town upset over the run</h2>
                  <span className="tiny">
                    {shade ? (shade.length ? 'Shaded: when the disruptions were on' : 'No disruptions in these runs') : 'Disruptions differ between these runs, so they aren’t shaded'}
                  </span>
                </header>
                <div className="body notebook">
                  <CompareChart runs={shown} shaded={shade} />
                </div>
              </section>
              <section className="card register" aria-labelledby="side-title">
                <header>
                  <h2 id="side-title">Side by side</h2>
                </header>
                <div className="tablewrap">
                  <table className="data">
                    <thead>
                      <tr>
                        <th scope="col">Run</th>
                        <th scope="col" className="n">
                          Index
                        </th>
                        <th scope="col" className="n">
                          Whole-town peak
                        </th>
                        <th scope="col">When it peaked</th>
                        {shown.length === 2 && (
                          <th scope="col" className="n">
                            Difference
                          </th>
                        )}
                        <th scope="col">Decided by</th>
                        <th scope="col">Residents seed</th>
                        <th scope="col">
                          <span className="sr">Open</span>
                        </th>
                      </tr>
                    </thead>
                    <tbody>
                      {shown.map((c, i) => {
                        const r = asRun(c);
                        const s = c.summary.all;
                        const other = shown.length === 2 ? shown[1 - i].hit_index : null;
                        return (
                          <tr key={r.run_id}>
                            <td>
                              <span className="runcell">
                                <LineKey slot={i} />
                                <b>{runLabel(r)}</b>
                              </span>
                            </td>
                            <td className="n num">{c.hit_index.toFixed(1)}</td>
                            <td className="n num">{indexText(s.peak)}</td>
                            <td>{tickLabel(s.peak_tick)}</td>
                            {other !== null && (
                              <td className={gapShown(c.hit_index, other) >= TIE ? 'n num up' : 'n num'}>{gapShown(c.hit_index, other) >= TIE ? `+${gapShown(c.hit_index, other).toFixed(1)}` : '–'}</td>
                            )}
                            <td>{deciderWord(r)}</td>
                            <td className="mono small">{r.config.seed ?? '?'}</td>
                            <td>
                              <a className="btn small" href={href({ name: 'run', id: r.run_id })}>
                                <Icon name="open" small />
                                Open
                              </a>
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </section>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
