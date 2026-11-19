import { memo, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import {
  isNight,
  plainRefs,
  tickLabel,
  type CityMap,
  type ConfigDisruption,
  type DecisionEntry,
  type ResidentDetail,
} from '../api';
import { token, upsetColour } from '../lib/colour';
import { MEMORY_KINDS, decisionText, quoteOf, replyBadges, triggerText, upsetOutOf10 } from '../lib/words';
import { Icon } from '../ui/Icons';

const SHOWN = 8;

/** "Find a resident": a list that picks on Enter or click, never on a bare arrow key. */
function Finder({ ids, selected, onPick }: { ids: number[]; selected: number | null; onPick: (id: number, el: HTMLElement) => void }) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const btn = useRef<HTMLButtonElement>(null);
  const list = useRef<HTMLUListElement>(null);
  const listId = useId();
  useEffect(() => {
    if (!open) return;
    list.current?.focus();
    const off = (e: MouseEvent) => {
      if (!list.current?.contains(e.target as Node) && e.target !== btn.current) setOpen(false);
    };
    document.addEventListener('mousedown', off);
    return () => document.removeEventListener('mousedown', off);
  }, [open]);
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: 'nearest' });
  }, [active, open]);
  const choose = (i: number) => {
    setOpen(false);
    onPick(ids[i], btn.current!);
  };
  return (
    <div className="finder">
      <span className="label" id={`${listId}-l`}>
        Find a resident
      </span>
      <button
        ref={btn}
        type="button"
        className="finderbtn"
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-labelledby={`${listId}-l ${listId}-v`}
        onClick={() => {
          setActive(Math.max(0, selected === null ? 0 : ids.indexOf(selected)));
          setOpen((o) => !o);
        }}
      >
        <span id={`${listId}-v`}>{selected === null ? 'Choose…' : `Resident ${selected}`}</span>
        <Icon name="down" small />
      </button>
      {open && (
        <ul
          ref={list}
          className="finderlist popover"
          role="listbox"
          tabIndex={-1}
          aria-labelledby={`${listId}-l`}
          aria-activedescendant={`${listId}-${active}`}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') setActive((a) => Math.min(ids.length - 1, a + 1));
            else if (e.key === 'ArrowUp') setActive((a) => Math.max(0, a - 1));
            else if (e.key === 'Home') setActive(0);
            else if (e.key === 'End') setActive(ids.length - 1);
            else if (e.key === 'Enter' || e.key === ' ') choose(active);
            else if (e.key === 'Escape') {
              setOpen(false);
              btn.current?.focus();
            } else return;
            e.preventDefault();
            e.stopPropagation();
          }}
        >
          {ids.map((id, i) => (
            <li
              key={id}
              id={`${listId}-${i}`}
              role="option"
              aria-selected={i === active}
              className={id === selected ? 'current' : undefined}
              onMouseEnter={() => setActive(i)}
              onClick={() => choose(i)}
            >
              Resident {id}
              {id === selected && <Icon name="check" small label="Showing now" />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function Meta({ d }: { d: DecisionEntry }) {
  const upset = upsetOutOf10(d);
  const trig = triggerText(d);
  return (
    <span className="meta">
      {upset !== null && <span>Upset {upset} of 10</span>}
      {trig && <span>{trig}</span>}
      {replyBadges(d).map((b) => (
        <span key={b} className="badge">
          {b}
        </span>
      ))}
    </span>
  );
}

interface Props {
  map: CityMap;
  disruptions: ConfigDisruption[];
  nTicks: number;
  done: number;
  /** The quarter-day the list shows (may be held still while the reader is in the panel). */
  tick: number;
  /** The quarter-day the playhead is at. */
  nowTick: number;
  decisions: DecisionEntry[] | null;
  hasDecisions: boolean;
  burdenNow: Map<number, number>;
  residentIds: number[];
  selected: number | null;
  /** The picked resident's story, loaded by the page. */
  detail: ResidentDetail | null;
  detailError: string | null;
  where: string;
  onSelect: (id: number | null, opener?: HTMLElement | null) => void;
  onSeek: (tick: number) => void;
  onCatchUp: () => void;
  onHold: (holding: boolean) => void;
  focusKey: number;
}

/** The side panel: what residents said now, or one resident's story so far. */
function ResidentsPanel(p: Props) {
  const heading = useRef<HTMLHeadingElement>(null);
  const [showAll, setShowAll] = useState(false);
  const [showLater, setShowLater] = useState(false);
  const { detail, detailError } = p;
  // The chart is drawn in real pixels so the marks stay round.
  const chartBox = useRef<SVGSVGElement>(null);
  const [cw, setCw] = useState(340);
  useLayoutEffect(() => {
    const el = chartBox.current;
    if (!el) return;
    const measure = () => setCw(Math.max(120, Math.round(el.getBoundingClientRect().width)));
    measure();
    const ro = new ResizeObserver(measure);
    ro.observe(el);
    return () => ro.disconnect();
  }, [p.selected, !!detail]);

  useEffect(() => setShowAll(false), [p.tick]);
  useEffect(() => setShowLater(false), [p.selected]);
  // Move focus to the heading when the view changes because someone picked or closed a resident.
  useEffect(() => {
    if (p.focusKey > 0) heading.current?.focus();
  }, [p.focusKey]);

  const finder = (
    <Finder ids={p.residentIds} selected={p.selected} onPick={(id, el) => p.onSelect(id, el)} />
  );
  let header: ReactNode;
  let body: ReactNode;

  if (p.selected === null) {
    // Most upset first; residents who only kept to their routine fold into one line at the end.
    const upset = (d: DecisionEntry) => p.burdenNow.get(d.agent_id) ?? d.upset_raw ?? 0;
    const all = [...(p.decisions ?? [])].sort((a, b) => upset(b) - upset(a));
    const quiet = all.filter((d) => d.action === 'do_nothing' && !d.utterance);
    const list = all.filter((d) => !quiet.includes(d));
    const shown = showAll ? list : list.slice(0, SHOWN);
    const entry = (d: DecisionEntry) => (
      <button
        key={`${d.agent_id}-${d.call_kind}`}
        type="button"
        className="entry"
        data-agent={d.agent_id}
        aria-label={`Resident ${d.agent_id} ${decisionText(d, p.map)}`}
        onClick={(e) => p.onSelect(d.agent_id, e.currentTarget)}
      >
        <span className="who" aria-hidden="true">
          <span className="dot" style={{ background: upsetColour(p.burdenNow.get(d.agent_id) ?? 0) }} />
          Resident {d.agent_id} {decisionText(d, p.map)}
        </span>
        {d.utterance && <span className="voice">“{plainRefs(d.utterance, p.map)}”</span>}
        {d.rationale && <span className={d.call_kind === 'reflect' ? 'voice' : 'why'}>{d.call_kind === 'reflect' ? `“${plainRefs(d.rationale, p.map)}”` : plainRefs(d.rationale, p.map)}</span>}
        <Meta d={d} />
      </button>
    );
    header = (
      <header>
        <div>
          <h2 ref={heading} tabIndex={-1}>
            What residents said
          </h2>
          <div className="when mono">{tickLabel(p.tick)}</div>
        </div>
        {finder}
      </header>
    );
    body = !p.hasDecisions ? (
      <p className="empty">
        This run used the distance rule, so residents make no decisions and say nothing. Their upset comes from how close they are to a disruption. Open a run that used an AI model to read what residents decided.
      </p>
    ) : isNight(p.tick) ? (
      <p className="empty">Night. Everyone is at home, and nobody decides anything until morning.</p>
    ) : p.decisions === null ? (
      <p className="empty">Loading what residents decided…</p>
    ) : all.length === 0 ? (
      <p className="empty">No one reacted at this moment. Residents only decide when something gives them a reason, so try the next morning or jump to a disruption.</p>
    ) : (
      <>
        {shown.map(entry)}
        {list.length > shown.length && (
          <button type="button" className="linkbtn" onClick={() => setShowAll(true)}>
            Show {list.length - shown.length} more
          </button>
        )}
        {quiet.length > 0 && (
          <details className="quiet">
            <summary>
              {quiet.length} {quiet.length === 1 ? 'resident' : 'residents'} kept to their routine
            </summary>
            {quiet.map(entry)}
          </details>
        )}
      </>
    );
  } else {
    const id = p.selected;
    header = (
      <header>
        <div>
          <h2 ref={heading} tabIndex={-1}>
            Resident {id}
          </h2>
          <div className="here">{p.where}</div>
        </div>
        <button type="button" className="iconbtn" aria-label="Back to what residents said" onClick={() => p.onSelect(null)}>
          <Icon name="close" />
        </button>
        {finder}
      </header>
    );
    if (detailError) body = <p className="empty">{detailError}</p>;
    else if (!detail) body = <p className="empty">Loading Resident {id}…</p>;
    else {
      const past = detail.decisions.filter((r) => r.tick <= p.nowTick).reverse();
      const future = detail.decisions.filter((r) => r.tick > p.nowTick && r.tick < p.done);
      const mems = detail.memories.filter((m) => m.tick <= p.nowTick).reverse();
      const later = detail.memories.filter((m) => m.tick > p.nowTick && m.tick < p.done).length;
      const burden = detail.burden.filter(([t]) => t < p.done);
      let hi = burden[0] ?? [0, 0];
      for (const b of burden) if (b[1] > hi[1]) hi = b;
      const now = burden.find(([t]) => t === p.nowTick)?.[1] ?? 0;
      const ch = 120;
      const xx = (t: number) => (t / p.nTicks) * cw;
      const yy = (v: number) => 8 + (1 - v) * (ch - 16);
      const react = (r: (typeof detail.decisions)[number], later: boolean) => (
        <div className="react" key={`${r.tick}-${r.decision.call_kind}`}>
          <div className="top">
            {decisionText(r.decision, p.map).replace(/^./, (c) => c.toUpperCase())}
            <span className="mono">
              <button type="button" className="ticklink" onClick={() => p.onSeek(r.tick)}>
                {tickLabel(r.tick)}
              </button>
              {later && <b className="later">Later</b>}
            </span>
          </div>
          {r.decision.utterance && <div className="voice">“{plainRefs(r.decision.utterance, p.map)}”</div>}
          {r.decision.rationale && (
            <div className={r.decision.call_kind === 'reflect' ? 'voice' : 'why'}>
              {r.decision.call_kind === 'reflect' ? `“${plainRefs(r.decision.rationale, p.map)}”` : plainRefs(r.decision.rationale, p.map)}
            </div>
          )}
          <Meta d={r.decision} />
        </div>
      );
      body = (
        <>
          <h3 className="sub">
            How upset they were<span className="mono">now {Math.round(now * 10)} of 10</span>
          </h3>
          <svg
            className="uchart"
            viewBox={`0 0 ${cw} ${ch}`}
            ref={chartBox}
            role="group"
            aria-label={`Upset over the run: highest ${Math.round(hi[1] * 10)} of 10 on ${tickLabel(hi[0]).toLowerCase()}; now ${Math.round(now * 10)} of 10. Click to jump to a moment; each dot is a reaction.`}
            onClick={(e) => {
              const b = e.currentTarget.getBoundingClientRect();
              p.onSeek(Math.max(0, Math.min(p.done - 1, Math.floor(((e.clientX - b.left) / b.width) * p.nTicks))));
            }}
          >
            {p.disruptions.map((d, k) => (
              <rect
                key={k}
                x={xx(d.start_tick)}
                y={0}
                width={xx(d.start_tick + d.duration) - xx(d.start_tick)}
                height={ch}
                fill={d.kind === 'road_closure' ? token('--yellow') : d.kind === 'construction' ? token('--orange') : token('--red')}
                opacity={0.16}
              />
            ))}
            {[0.5, 1].map((v) => (
              <line key={v} x1={0} x2={cw} y1={yy(v)} y2={yy(v)} stroke={token('--ink')} strokeOpacity={0.1} vectorEffect="non-scaling-stroke" />
            ))}
            <polyline
              points={burden.map(([t, v]) => `${xx(t + 0.5).toFixed(1)},${yy(v).toFixed(1)}`).join(' ')}
              fill="none"
              stroke={token('--u4')}
              strokeWidth={1.8}
              vectorEffect="non-scaling-stroke"
            />
            <line x1={xx(p.nowTick + 0.5)} x2={xx(p.nowTick + 0.5)} y1={0} y2={ch} stroke={token('--action')} strokeWidth={1.5} vectorEffect="non-scaling-stroke" />
            {detail.decisions.map((r) => {
              const q = quoteOf(r.decision);
              const v = burden.find(([t]) => t === r.tick)?.[1];
              if (r.tick >= p.done || v === undefined) return null;
              const label = q ? `${tickLabel(r.tick)}: “${q.slice(0, 60)}”` : `${tickLabel(r.tick)}: ${decisionText(r.decision, p.map)}`;
              const go = () => p.onSeek(r.tick);
              return (
                <circle
                  key={`${r.tick}-${r.decision.call_kind}`}
                  className="mark"
                  data-tick={r.tick}
                  cx={xx(r.tick + 0.5)}
                  cy={yy(v)}
                  r={3.5}
                  fill={token(q ? '--ink' : '--ink-3')}
                  stroke={token('--paper')}
                  strokeWidth={1.5}
                  role="button"
                  tabIndex={0}
                  aria-label={label}
                  onClick={(e) => {
                    e.stopPropagation();
                    go();
                  }}
                  onKeyDown={(e) => {
                    if (e.key === 'Enter' || e.key === ' ') {
                      e.preventDefault();
                      go();
                    }
                  }}
                />
              );
            })}
          </svg>
          <div className="uaxis mono" aria-hidden="true">
            <span>Day 1</span>
            <span>10 of 10 at the top</span>
            <span>Day {Math.ceil(p.nTicks / 4)}</span>
          </div>
          <h3 className="sub">
            Reactions so far<span className="mono">{past.length} of {past.length + future.length}</span>
          </h3>
          {past.length ? past.map((r) => react(r, false)) : <p className="empty">No reactions yet at this moment.</p>}
          {future.length > 0 &&
            (showLater ? (
              <>
                {future.map((r) => react(r, true))}
                <button type="button" className="linkbtn" onClick={() => setShowLater(false)}>
                  Hide later reactions
                </button>
              </>
            ) : (
              <button type="button" className="linkbtn" onClick={() => setShowLater(true)}>
                Show {future.length} later reaction{future.length > 1 ? 's' : ''}
              </button>
            ))}
          <h3 className="sub">What they remember up to now</h3>
          {mems.length ? (
            mems.map((m) => (
              <div className="mem" key={m.memory_id}>
                <b className="mono">{MEMORY_KINDS[m.kind] ?? m.kind}</b>
                <span>{plainRefs(m.content, p.map)}</span>
              </div>
            ))
          ) : (
            <p className="empty">Nothing yet.</p>
          )}
          {later > 0 && <p className="more">{later} more memor{later === 1 ? 'y forms' : 'ies form'} later in the run</p>}
          <h3 className="sub">About this resident</h3>
            <dl className="traits">
              {detail.traits.map((t) => (
                <div key={t.name}>
                  <dt className="mono">{t.name}</dt>
                  <dd>{t.value}</dd>
                </div>
              ))}
            </dl>
        </>
      );
    }
  }

  return (
    <aside
      className="panel"
      aria-label="Residents"
      onMouseEnter={() => p.onHold(true)}
      onMouseLeave={() => p.onHold(false)}
      onFocus={() => p.onHold(true)}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget as Node)) p.onHold(false);
      }}
    >
      {header}
      {p.selected === null && p.tick !== p.nowTick && (
        <button type="button" className="newbar" onClick={p.onCatchUp}>
          <span>New at {tickLabel(p.nowTick).toLowerCase()}</span>
          <b>Show</b>
        </button>
      )}
      <div className="body">{body}</div>
    </aside>
  );
}

export default memo(ResidentsPanel);
