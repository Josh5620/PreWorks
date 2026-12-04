import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { deleteRun, fetchIndex, isOldTown, listRuns, plainError, renameRun, runLabel, type RunListItem } from '../api';
import { useHealth } from '../lib/health';
import { href } from '../router';
import RunPreview, { RunFacts } from '../runs/RunPreview';
import { Icon } from '../ui/Icons';
import { Progress, StatusBadge, Switch } from '../ui/kit';
import { useToast } from '../ui/toast';
import { madeText, indexText } from '../lib/words';
import '../styles/runs.css';

type SortKey = 'made' | 'name' | 'worst';

const comparable = (r: RunListItem) => r.status === 'complete' && !r.invalid;
function whyNotComparable(r: RunListItem): string {
  if (r.status === 'running') return 'Still running. Wait until it finishes.';
  if (r.status === 'pending') return 'Not started yet.';
  if (r.status === 'stopped') return 'Stopped early, so it can’t be compared. It can still be replayed.';
  if (r.status === 'failed') return 'This run failed.';
  return 'More than 2% of AI replies were lost, so it is left out of comparisons.';
}

function StatusCell({ r }: { r: RunListItem }) {
  const why =
    r.status === 'pending'
      ? 'Starts when the run before it finishes.'
      : r.status === 'stopped'
        ? r.ticks_done > 0
          ? 'Can be replayed, can’t be compared.'
          : 'Stopped before it started, so there is nothing to replay.'
        : r.status === 'failed'
          ? plainError(r.failure_reason ?? 'It stopped with an error.')
          : r.status === 'complete' && r.invalid
            ? 'More than 2% of AI replies were lost, so it is left out of comparisons.'
            : null;
  return (
    <div className="statuscell">
      <StatusBadge status={r.status} invalid={r.invalid} done={r.ticks_done} total={r.n_ticks} />
      {r.status === 'running' && <Progress small done={r.ticks_done} total={r.n_ticks} />}
      {why && <span className="why">{why}</span>}
    </div>
  );
}

/** Runs: every run in a list, with compare, rename and reuse, and the picked run previewed beside it. The home screen. */
export default function RunsPage() {
  const { down, retry } = useHealth();
  const say = useToast();
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [series, setSeries] = useState<Record<string, [number, number][]>>({});
  const [noIndex, setNoIndex] = useState<Record<string, true>>({});
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'made', dir: -1 });
  const [q, setQ] = useState('');
  const [picked, setPicked] = useState<string[]>([]);
  const [renaming, setRenaming] = useState<{ id: string; value: string } | null>(null);
  const [retrying, setRetrying] = useState(false);
  const [previewId, setPreviewId] = useState<string | null>(null);
  const [showOld, setShowOld] = useState(false);
  const asked = useRef(new Set<string>());

  const load = useCallback(async () => {
    try {
      setRuns(await listRuns());
      setError(null);
    } catch (e) {
      setError(plainError((e as Error).message));
    }
  }, []);
  useEffect(() => {
    void load();
  }, [load]);
  const active = runs?.some((r) => r.status === 'running' || r.status === 'pending') ?? false;
  useEffect(() => {
    if (!active) return;
    const id = window.setInterval(() => void load(), 2000);
    return () => window.clearInterval(id);
  }, [active, load]);
  useEffect(() => {
    if (!down) void load();
  }, [down, load]);

  // The index over each finished run (a finished run never changes, so ask once).
  useEffect(() => {
    for (const r of runs ?? []) {
      if (r.status !== 'complete' || asked.current.has(r.run_id)) continue;
      asked.current.add(r.run_id);
      const get = () => fetchIndex(r.run_id).then((s) => setSeries((w) => ({ ...w, [r.run_id]: s.all })));
      // one retry, then say so in the preview (the next change to the list asks again)
      get()
        .catch(get)
        .catch(() => {
          asked.current.delete(r.run_id);
          setNoIndex((n) => ({ ...n, [r.run_id]: true }));
        });
    }
  }, [runs]);

  const worst = useMemo(() => {
    const out: Record<string, number> = {};
    for (const [id, s] of Object.entries(series)) out[id] = Math.max(0, ...s.map(([, v]) => v));
    return out;
  }, [series]);
  const hasOld = runs?.some((r) => isOldTown(r.config)) ?? false;
  const listed = runs?.filter((r) => showOld || !isOldTown(r.config)).length ?? 0;
  const toggleOld = (on: boolean) => {
    setShowOld(on);
    // Hidden runs can't stay picked for comparing.
    if (!on) setPicked((p) => p.filter((id) => !runs?.some((r) => r.run_id === id && isOldTown(r.config))));
  };
  const shown = useMemo(() => {
    const list = (runs ?? []).filter(
      (r) => (showOld || !isOldTown(r.config)) && runLabel(r).toLowerCase().includes(q.trim().toLowerCase()),
    );
    const val = (r: RunListItem): string | number =>
      sort.key === 'name' ? runLabel(r).toLowerCase() : sort.key === 'worst' ? (worst[r.run_id] ?? -1) : (r.created_at ?? '9999');
    return [...list].sort((a, b) => {
      const x = val(a);
      const y = val(b);
      return (x < y ? -1 : x > y ? 1 : 0) * sort.dir;
    });
  }, [runs, q, sort, worst, showOld]);
  // The clicked or focused run, else the newest finished one, else the first.
  const preview = useMemo(() => {
    const newest = [...shown].filter((r) => r.status === 'complete').sort((a, b) => ((a.created_at ?? '') < (b.created_at ?? '') ? 1 : -1))[0];
    return shown.find((r) => r.run_id === previewId) ?? newest ?? shown[0] ?? null;
  }, [shown, previewId]);

  const togglePick = (r: RunListItem, on: boolean) => {
    if (on && picked.length >= 4) {
      say('You can compare up to 4 runs at once.');
      return;
    }
    setPicked((p) => (on ? [...p, r.run_id] : p.filter((x) => x !== r.run_id)));
  };
  const saveName = async () => {
    if (!renaming) return;
    const name = renaming.value.trim();
    try {
      const updated = await renameRun(renaming.id, name || null);
      setRuns((rs) => rs?.map((r) => (r.run_id === updated.run_id ? updated : r)) ?? rs);
      say(name ? `Renamed to “${name}”.` : 'Name cleared.');
      setRenaming(null);
    } catch (e) {
      say(plainError((e as Error).message));
    }
  };
  const remove = async (r: RunListItem, label: string) => {
    if (!window.confirm(`Delete “${label}” for good? This can’t be undone.`)) return;
    try {
      await deleteRun(r.run_id);
      setRuns((rs) => rs?.filter((x) => x.run_id !== r.run_id) ?? rs);
      setPicked((p) => p.filter((x) => x !== r.run_id));
      say(`Deleted “${label}”.`);
    } catch (e) {
      say(plainError((e as Error).message));
    }
  };
  const sortHead = (key: SortKey, label: string, cls?: string) => {
    const on = sort.key === key;
    return (
      <th scope="col" className={cls} aria-sort={on ? (sort.dir > 0 ? 'ascending' : 'descending') : undefined}>
        <button
          type="button"
          onClick={() => {
            // First click sorts, the second turns it round, the third goes back to newest first.
            const first = key === 'name' ? 1 : -1;
            setSort(!on ? { key, dir: first } : sort.dir === first ? { key, dir: -first as 1 | -1 } : { key: 'made', dir: -1 });
          }}
        >
          {label}
          <Icon small name={on ? (sort.dir > 0 ? 'up' : 'down') : 'sort'} />
        </button>
      </th>
    );
  };

  const n = picked.length;
  const canCompare = n >= 2 && n <= 4;
  const empty = runs !== null && runs.length === 0;
  // The list never arrived: say so instead of shimmering for ever.
  const unloaded = runs === null && !!error;

  return (
    <div className="page runs-page">
      <div className="pagehead">
        <h1>Runs</h1>
        <span className="count">
          {unloaded ? (
            'Not loaded'
          ) : runs === null ? (
            'Loading runs…'
          ) : (
            <>
              <span>{`${listed} run${listed === 1 ? '' : 's'}`}</span>
              {q && <span>{`${shown.length} shown`}</span>}
            </>
          )}
        </span>
        {/* An empty list has its own way forward, the guide sign, so one filled button is enough. */}
        {!empty && (
          <div className="actions">
            <a className="btn" href={href({ name: 'new', from: null })}>
              <Icon name="plus" />
              New run
            </a>
          </div>
        )}
      </div>

      {(down || (error && runs === null)) && (
        <div className="offline" role="alert">
          <Icon name="plug" />
          <div>
            <b>Can’t reach the simulator</b>
            <div className="subtle">
              It may not be running. Start the backend (see the README), then try again. Your runs are safe; they are stored on this computer.
            </div>
          </div>
          <button
            type="button"
            className={retrying ? 'btn busy' : 'btn'}
            onClick={async () => {
              setRetrying(true);
              const ok = await retry();
              if (ok) await load();
              else say('Still can’t reach the simulator.');
              setRetrying(false);
            }}
          >
            {retrying ? 'Trying…' : 'Try again'}
          </button>
        </div>
      )}

      <div className={preview ? 'runs-layout' : undefined}>
        <section className="card list" aria-labelledby="runs-title">
          <h2 className="sr" id="runs-title">
            All runs
          </h2>
          {!empty && !unloaded && (
            <div className="toolbar">
              <label className="sr" htmlFor="run-search">
                Find a run by name
              </label>
              <input
                id="run-search"
                className="input search"
                type="search"
                placeholder="Find a run by name"
                value={q}
                onChange={(e) => setQ(e.target.value)}
              />
              {hasOld && <Switch on={showOld} onChange={toggleOld} label="Show older runs" />}
              <div className="picked">
                <span className="tiny" aria-live="polite">
                  {n === 0 ? 'Tick 2 to 4 finished runs to compare them' : n === 1 ? 'Tick one more finished run' : `${n} picked`}
                </span>
                {canCompare ? (
                  <a className="btn" href={href({ name: 'compare', runs: picked })}>
                    <Icon name="compare" />
                    Compare {n} runs
                  </a>
                ) : (
                  <button type="button" className="btn" aria-disabled="true" onClick={() => say('Tick at least two finished runs first.')}>
                    <Icon name="compare" />
                    Compare
                  </button>
                )}
              </div>
            </div>
          )}

          {unloaded ? (
            <div className="state">
              <h2>Your runs aren’t shown yet</h2>
              <p>They are safe on this computer and appear here as soon as the simulator is running again.</p>
            </div>
          ) : runs === null ? (
            <div className="tablewrap">
              <table className="data" aria-busy="true" aria-label="Loading runs">
                <thead>
                  <tr>
                    <th scope="col" className="sel">
                      <span className="sr">Pick</span>
                    </th>
                    <th scope="col">Run</th>
                    <th scope="col">Status</th>
                    <th scope="col">Date</th>
                    <th scope="col" className="n">
                      Town peak
                    </th>
                    <th scope="col">
                      <span className="sr">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {Array.from({ length: 6 }, (_, i) => (
                    <tr key={i} className="skrow">
                      <td className="sel" />
                      <td>
                        <span className="sk" style={{ width: 220, height: 14 }} />
                        <span className="sk" style={{ width: 280, height: 10, marginTop: 8 }} />
                      </td>
                      <td>
                        <span className="sk" style={{ width: 90, height: 22 }} />
                      </td>
                      <td>
                        <span className="sk" style={{ width: 80, height: 12 }} />
                      </td>
                      <td>
                        <span className="sk" style={{ width: 28, height: 12, marginLeft: 'auto' }} />
                      </td>
                      <td>
                        <span className="sk" style={{ width: 110, height: 12, marginLeft: 'auto' }} />
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          ) : empty ? (
            <div className="state">
              <h2>No runs yet</h2>
              <p>Set up the town and its disruptions, choose who decides how residents react, then press Run. Finished runs are listed here.</p>
              <a className="guidesign" href={href({ name: 'new', from: null })}>
                <Icon name="turn" />
                Set up your first run
              </a>
            </div>
          ) : shown.length === 0 ? (
            <div className="state">
              <h2>{q ? `No run matches “${q}”` : 'Only older runs so far'}</h2>
              <p>{q ? 'Check the spelling, or clear the search to see all runs.' : 'Runs made on the older town are hidden. Show them, or set up a new run.'}</p>
              {q ? (
                <button type="button" className="btn" onClick={() => setQ('')}>
                  Clear search
                </button>
              ) : (
                <button type="button" className="btn" onClick={() => setShowOld(true)}>
                  Show older runs
                </button>
              )}
            </div>
          ) : (
            <div className="tablewrap">
              <table className="data">
                <thead>
                  <tr>
                    <th className="sel">
                      <span className="sr">Pick to compare</span>
                    </th>
                    {sortHead('name', 'Run')}
                    <th scope="col">Status</th>
                    {sortHead('made', 'Date')}
                    {sortHead('worst', 'Town peak', 'n')}
                    <th scope="col">
                      <span className="sr">Actions</span>
                    </th>
                  </tr>
                </thead>
                <tbody>
                  {shown.map((r) => {
                    const label = runLabel(r);
                    const can = comparable(r);
                    const isPicked = picked.includes(r.run_id);
                    const live = r.status === 'running' || r.status === 'pending';
                    return (
                      <tr
                        key={r.run_id}
                        aria-selected={isPicked || undefined}
                        aria-current={preview?.run_id === r.run_id ? 'true' : undefined}
                        onClick={(e) => {
                          if (!(e.target as HTMLElement).closest('a, button, input, label')) setPreviewId(r.run_id);
                        }}
                        onFocusCapture={() => setPreviewId(r.run_id)}
                      >
                        <td className="sel">
                          <label className="check" title={can ? 'Pick to compare' : whyNotComparable(r)}>
                            <input
                              type="checkbox"
                              checked={isPicked}
                              disabled={!can}
                              onChange={(e) => togglePick(r, e.target.checked)}
                              aria-label={`Pick ${label} to compare`}
                            />
                          </label>
                        </td>
                        <td className="name">
                          {renaming?.id === r.run_id ? (
                            <div className="renamebox">
                              <label className="sr" htmlFor={`rn-${r.run_id}`}>
                                New name
                              </label>
                              <input
                                id={`rn-${r.run_id}`}
                                className="input"
                                value={renaming.value}
                                maxLength={80}
                                autoFocus
                                onFocus={(e) => e.target.select()}
                                onChange={(e) => setRenaming({ id: r.run_id, value: e.target.value })}
                                onKeyDown={(e) => {
                                  if (e.key === 'Enter') void saveName();
                                  if (e.key === 'Escape') setRenaming(null);
                                }}
                              />
                              <button type="button" className="btn small" onClick={() => void saveName()}>
                                Save
                              </button>
                              <button type="button" className="btn small quiet" onClick={() => setRenaming(null)}>
                                Cancel
                              </button>
                            </div>
                          ) : (
                            <span className="title">
                              <a href={href({ name: 'run', id: r.run_id })}>{label}</a>
                              {isOldTown(r.config) && <span className="tag">old town</span>}
                            </span>
                          )}
                          <RunFacts run={r} />
                        </td>
                        <td>
                          <StatusCell r={r} />
                        </td>
                        <td className="date">{madeText(r.created_at)}</td>
                        <td className="n">
                          {worst[r.run_id] !== undefined ? (
                            <>
                              {indexText(worst[r.run_id])}
                              <span className="tiny"> of 10</span>
                            </>
                          ) : (
                            <span className="tiny" title="Only finished runs have a worst moment">
                              –
                            </span>
                          )}
                        </td>
                        <td>
                          <div className="acts">
                            <a className="btn small quiet" href={href({ name: 'run', id: r.run_id })}>
                              {live ? 'Watch' : 'Open'}
                            </a>
                            <button
                              type="button"
                              className="iconbtn"
                              aria-label={`Rename ${label}`}
                              title="Rename"
                              onClick={() => setRenaming({ id: r.run_id, value: r.name ?? label })}
                            >
                              <Icon small name="edit" />
                            </button>
                            <a className="iconbtn" href={href({ name: 'new', from: r.run_id })} aria-label={`Reuse the settings of ${label}`} title="Reuse these settings">
                              <Icon small name="copy" />
                            </a>
                            {!live && (
                              <button type="button" className="iconbtn" aria-label={`Delete ${label}`} title="Delete" onClick={() => void remove(r, label)}>
                                <Icon small name="trash" />
                              </button>
                            )}
                          </div>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </section>
        {preview && <RunPreview key={preview.run_id} run={preview} series={series[preview.run_id] ?? null} noIndex={!!noIndex[preview.run_id]} />}
      </div>
    </div>
  );
}
