import { useEffect, useRef, useState, type RefObject } from 'react';
import {
  DECIDER_LABELS,
  plainError,
  renameRun,
  residentsLabel,
  runLabel,
  tickLabel,
  townFacts,
  type CityMap,
  type RunStats,
  type RunStatusResponse,
  PLACE_KIND_NAMES,
} from '../api';
import { href } from '../router';
import { PALETTE } from '../lib/town3d/palette';
import { disruptionTitle } from '../lib/names';
import { lengthText, strengthWord } from '../lib/words';
import { Icon } from '../ui/Icons';
import { useToast } from '../ui/toast';

/** Closes on Escape or a click outside, and gives focus back to the button that opened it. */
export function usePopover(): {
  open: boolean;
  setOpen: (v: boolean) => void;
  button: RefObject<HTMLButtonElement>;
  box: RefObject<HTMLDivElement>;
} {
  const [open, setOpen] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const key = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        e.stopPropagation();
        setOpen(false);
        button.current?.focus();
      }
    };
    const click = (e: MouseEvent) => {
      if (!box.current?.contains(e.target as Node) && !button.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('keydown', key, true);
    document.addEventListener('mousedown', click);
    return () => {
      document.removeEventListener('keydown', key, true);
      document.removeEventListener('mousedown', click);
    };
  }, [open]);
  return { open, setOpen, button, box };
}


/** One key row: a swatch per label in the upset colours from --u{from} up. */
function UpsetKey({ title, labels, unit, from, ring }: { title: string; labels: string[]; unit: string; from: number; ring?: boolean }) {
  return (
    <div className="ukey">
      <span className="ukt">{title}</span>
      <span className="uks" style={{ gridTemplateColumns: `repeat(${labels.length}, 1fr) auto` }}>
        {labels.map((l, i) => (
          <span key={l}>
            <i className={ring ? 'ring' : undefined} style={{ ['--c' as string]: `var(--u${from + i})` }} />
            {l}
          </span>
        ))}
        <span>{unit}</span>
      </span>
    </div>
  );
}

const hex = (c: number) => `#${c.toString(16).padStart(6, '0')}`;
/** Each kind's roof colour, as drawn in lib/town3d/buildings.ts. */
const ROOF = { home: PALETTE.roof.home[0], shop: PALETTE.roof.shop[0], work: PALETTE.glass, civic: PALETTE.dome, park: PALETTE.park };

/** The heat view's key: where everyone lost steps from day 1 to now, scaled to the busiest road. */
export function HeatKey() {
  return (
    <span className="ukt heatkey view">
      <i aria-hidden="true" />
      Steps lost here since day 1 (everyone stuck in traffic). Darkest: the roads that clogged most.
    </span>
  );
}

/** How upset shows on the map: a home and its plot in a warmer colour, and streets shaded a deeper dark orange where
 *  more time was lost; then the five kinds of building by their roof colour. */
export function UpsetKeys() {
  return (
    <>
      <UpsetKey title="Home and its plot coloured by the most upset person living there" labels={['2–3', '4–5', '6–7', '8–10']} unit="of 10" from={1} />
      <span className="ukt heatkey">
        <i aria-hidden="true" />
        Street shaded dark orange, deeper where residents lost 1-2, 3-5 or 6+ steps this quarter-day
      </span>
      <span className="kindkey">
        {(['home', 'shop', 'work', 'civic', 'park'] as const).map((k) => (
          <span key={k}>
            <i aria-hidden="true" style={{ ['--c' as string]: hex(ROOF[k]) }} />
            {PLACE_KIND_NAMES[k]}
          </span>
        ))}
      </span>
    </>
  );
}


/** The run's settings and AI accounting, with rename, reuse and compare. */
export function RunDetails({
  run,
  stats,
  map,
  onRenamed,
}: {
  run: RunStatusResponse;
  map: CityMap | null;
  stats: RunStats | null;
  onRenamed: (run: RunStatusResponse) => void;
}) {
  const say = useToast();
  const [name, setName] = useState(run.name ?? '');
  const [editing, setEditing] = useState(false);
  const c = run.config;
  const save = async () => {
    try {
      const updated = await renameRun(run.run_id, name.trim() || null);
      onRenamed(updated);
      setEditing(false);
      say(name.trim() ? `Renamed to “${name.trim()}”.` : 'Name cleared.');
    } catch (e) {
      say(plainError((e as Error).message));
    }
  };
  const ai = run.decider !== 'none';
  return (
    <>
      <div className="dhead">
        {editing ? (
          <div className="renamebox">
            <label className="sr" htmlFor="rd-name">
              Run name
            </label>
            <input
              id="rd-name"
              className="input"
              value={name}
              maxLength={80}
              autoFocus
              placeholder={runLabel({ ...run, name: null })}
              onChange={(e) => setName(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter') void save();
                if (e.key === 'Escape') {
                  e.stopPropagation();
                  setEditing(false);
                }
              }}
            />
            <button type="button" className="btn small" onClick={() => void save()}>
              Save name
            </button>
          </div>
        ) : (
          <>
            <h2>{runLabel(run)}</h2>
            <button type="button" className="btn small" onClick={() => setEditing(true)}>
              <Icon small name="edit" />
              Rename
            </button>
          </>
        )}
      </div>
      <dl className="details">
        <div>
          <dt>Residents</dt>
          <dd className="parts">
            <span>{c.n_agents ?? '?'}</span>
            <span>{residentsLabel(c).toLowerCase()}</span>
          </dd>
        </div>
        <div>
          <dt>Seeds</dt>
          <dd className="mono parts">
            {[`residents ${c.seed ?? '?'}`, ...townFacts(c)].map((f) => (
              <span key={f}>{f}</span>
            ))}
          </dd>
        </div>
        <div>
          <dt>Length</dt>
          <dd>{lengthText(run.n_ticks)}</dd>
        </div>
        <div>
          <dt>Who decided</dt>
          <dd className="parts">
            <span>{DECIDER_LABELS[run.decider]}</span>
            {run.model && <span>{run.model}</span>}
          </dd>
        </div>
        <div className="wide">
          <dt>Disruptions</dt>
          <dd>
            {(c.disruptions ?? []).length === 0
              ? 'None'
              : (c.disruptions ?? []).map((d, i) => (
                  <span key={i} className="dline">
                    {disruptionTitle(map, d)}: {tickLabel(d.start_tick).toLowerCase()}, for {lengthText(d.duration)}, {strengthWord(d.severity)} ({d.severity.toFixed(2)})
                  </span>
                ))}
          </dd>
        </div>
        {ai && stats && (
          <div className="wide">
            <dt>AI replies</dt>
            <dd className="mono parts">
              <span>{stats.decisions} decisions</span>
              <span>{(stats.lost_rate * 100).toFixed(1)}% lost</span>
              <span>{stats.reflections} reflections</span>
              <span>{stats.calls} calls</span>
              <span>${stats.cost.toFixed(3)}</span>
            </dd>
          </div>
        )}
        <div className="wide">
          <dt>Run ID</dt>
          <dd className="mono">{run.run_id}</dd>
        </div>
      </dl>
      <div className="dacts">
        <a className="btn small" href={href({ name: 'new', from: run.run_id })}>
          <Icon small name="copy" />
          Reuse settings
        </a>
        {run.status === 'complete' && !run.invalid && (
          <a className="btn small" href={href({ name: 'compare', runs: [run.run_id] })}>
            <Icon small name="compare" />
            Compare with another run
          </a>
        )}
      </div>
    </>
  );
}
