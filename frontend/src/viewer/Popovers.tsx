import { useEffect, useRef, useState, type ReactNode, type RefObject } from 'react';
import {
  DECIDER_LABELS,
  PLACE_KIND_NAMES,
  plainError,
  renameRun,
  residentsLabel,
  runLabel,
  tickLabel,
  townFacts,
  type CityMap,
  type RunStats,
  type RunStatusResponse,
} from '../api';
import { href } from '../router';
import { disruptionTitle } from '../lib/names';
import { lengthText, strengthWord } from '../lib/words';
import { Icon, SignIcon } from '../ui/Icons';
import { useToast } from '../ui/toast';

const KIND_TOKEN = { work: 'var(--flat-1)', shop: 'var(--flat-2)', civic: 'var(--roof-2)', park: 'var(--park)' } as const;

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

function KeyRow({ icon, children }: { icon: ReactNode; children: ReactNode }) {
  return (
    <li>
      <span className="ki">{icon}</span>
      <span>{children}</span>
    </li>
  );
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

/** How upset shows on the map: rings round homes and colour along streets, each in the four upset colours. */
export function UpsetKeys() {
  return (
    <>
      <UpsetKey title="Home ring: the most upset person living there" labels={['2–3', '4–5', '6–7', '8–10']} unit="of 10" from={1} ring />
      <UpsetKey title="Street colour: time residents lost there this quarter-day" labels={['1–2', '3–5', '6+']} unit="steps" from={2} />
    </>
  );
}

/** What the map's signs, colours and dots mean, and the keyboard keys. */
export function MapKey() {
  return (
    <>
      <h2>Map key</h2>
      <div>
        <h3>Disruptions</h3>
        <ul>
          <KeyRow icon={<SignIcon name="cn" />}>Construction: closes a building and slows the roads around it</KeyRow>
          <KeyRow icon={<SignIcon name="cl" />}>Road closure: barriers at both ends</KeyRow>
          <KeyRow icon={<SignIcon name="rb" />}>Roadblock: one blocked spot</KeyRow>
          <KeyRow icon={null}>Faded means it has not started yet. A black slash means it has ended.</KeyRow>
        </ul>
      </div>
      <div>
        <h3>Buildings</h3>
        <ul>
          <KeyRow icon={<span className="sw" style={{ background: 'var(--roof-1)' }} />}>{PLACE_KIND_NAMES.home}</KeyRow>
          {(['work', 'shop', 'civic', 'park'] as const).map((k) => (
            <KeyRow key={k} icon={<span className="sw" style={{ background: KIND_TOKEN[k] }} />}>
              {PLACE_KIND_NAMES[k]}
            </KeyRow>
          ))}
        </ul>
      </div>
      <div className="ukeys">
        <h3>Upset on the map</h3>
        <UpsetKeys />
      </div>
      <div>
        <h3>Residents and numbers</h3>
        <ul>
          <KeyRow
            icon={
              <svg viewBox="-1 -1 2 2" width="22" height="22" aria-hidden="true">
                <circle cx="-.2" r=".46" fill="#fff" stroke="var(--ink)" strokeWidth=".11" />
                <path d="M.32 -.22 L.72 0 L.32 .22 Z" fill="var(--ink)" />
              </svg>
            }
          >
            On the move, pointing where they are going
          </KeyRow>
          <KeyRow
            icon={
              <svg viewBox="-1 -1 2 2" width="22" height="22" aria-hidden="true">
                <rect x="-.7" y="-.4" width="1.4" height=".8" rx=".18" fill="var(--car)" />
              </svg>
            }
          >
            Traffic only: no AI, no mood
          </KeyRow>
          <KeyRow icon={null}>Click a home or a resident to read what they said</KeyRow>
          <KeyRow icon={null}>Disruption index: how upset the whole town is, 0 to 100. Upset residents: those at 5 of 10 or more.</KeyRow>
        </ul>
      </div>
      <div>
        <h3>Keyboard</h3>
        <div className="keys">
          <kbd>Space</kbd>
          <span>Play or pause</span>
          <kbd>← →</kbd>
          <span>A quarter-day back or forward (Shift: a whole day)</span>
          <kbd>Home End</kbd>
          <span>Start or end of the run</span>
          <kbd>1 2 3 4</kbd>
          <span>Speed</span>
          <kbd>Esc</kbd>
          <span>Close</span>
        </div>
      </div>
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
          <dd>
            {c.n_agents ?? '?'} · {residentsLabel(c).toLowerCase()}
          </dd>
        </div>
        <div>
          <dt>Seeds</dt>
          <dd className="mono">
            {[`residents ${c.seed ?? '?'}`, ...townFacts(c)].join(' · ')}
          </dd>
        </div>
        <div>
          <dt>Length</dt>
          <dd>{lengthText(run.n_ticks)}</dd>
        </div>
        <div>
          <dt>Who decided</dt>
          <dd>
            {DECIDER_LABELS[run.decider]}
            {run.model ? ` · ${run.model}` : ''}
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
            <dd className="mono">
              {stats.decisions} decisions · {(stats.lost_rate * 100).toFixed(1)}% lost · {stats.reflections} reflections · {stats.calls} calls · ${stats.cost.toFixed(3)}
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
