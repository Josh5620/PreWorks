import { useEffect, useState } from 'react';
import { KIND_LABELS, PHASES, TICKS_PER_DAY, dayOf, tickLabel, type CityMap, type DisruptionKind } from '../api';
import { disruptionTitle } from '../lib/names';
import { lengthText, strengthWord } from '../lib/words';
import { Icon, SignIcon, type SignName } from '../ui/Icons';
import { ErrText, Field, Range, Stepper } from '../ui/kit';
import { num, type DraftDisruption, type Problem } from './draft';

export const SIGN: Record<DisruptionKind, SignName> = { construction: 'cn', road_closure: 'cl', roadblock: 'rb' };

/** Text for a stepper that keeps what the person is typing until it is a valid number. */
function useNumberText(value: number, show: (v: number) => string) {
  const [text, setText] = useState(show(value));
  useEffect(() => {
    if (num(text) !== value) setText(show(value));
    // Only when the value changes from outside.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value]);
  return [text, setText] as const;
}

/** One disruption in the New run list: its head, and when open its strength, timing, Move and Remove. */
export default function DisruptionItem({
  d,
  map,
  no,
  open,
  problem,
  ticks,
  onToggle,
  onChange,
  onMove,
  onRemove,
}: {
  d: DraftDisruption;
  map: CityMap | null;
  no: number;
  open: boolean;
  problem?: Problem;
  /** The run's length in quarter-days, for the end-time hint. */
  ticks: number;
  onToggle: () => void;
  onChange: (patch: Partial<DraftDisruption>) => void;
  onMove: () => void;
  onRemove: () => void;
}) {
  const id = `dis-${d.key}`;
  const part = d.start_tick % TICKS_PER_DAY;
  const [day, setDay] = useNumberText(dayOf(d.start_tick), String);
  const [lasts, setLasts] = useNumberText(d.duration / TICKS_PER_DAY, String);
  const name = map ? disruptionTitle(map, d) : KIND_LABELS[d.kind];
  return (
    <div className={`dis${open ? ' sel' : ''}${problem ? ' bad' : ''}`}>
      <button type="button" className="head" aria-expanded={open} aria-controls={`${id}-edit`} onClick={onToggle} data-dis={d.key}>
        <span className="no">{no}</span>
        <SignIcon name={SIGN[d.kind]} />
        <span>
          <b>
            {name}
            {d.kind === 'road_closure' && <span className="tiny"> {d.tiles.length} tiles</span>}
          </b>
          <span className="when">
            {tickLabel(d.start_tick)}, for {lengthText(d.duration)}
          </span>
        </span>
        <span className="sev">
          {problem ? (
            <>
              <Icon name="alert" small label="Has a problem" />
            </>
          ) : (
            strengthWord(d.severity)
          )}
        </span>
      </button>
      {open && (
        <div className="edit" id={`${id}-edit`}>
          <Field label="Strength" htmlFor={`${id}-sev`} hint={d.kind === 'construction' ? 'Stronger works slow more roads around the building.' : undefined}>
            <Range id={`${id}-sev`} value={d.severity} word={strengthWord} onChange={(v) => onChange({ severity: v })} />
          </Field>
          <div className="row2">
            <Field label="Starts on day" htmlFor={`${id}-day`}>
              <Stepper
                id={`${id}-day`}
                value={day}
                min={1}
                labelLess="A day earlier"
                labelMore="A day later"
                onChange={(v) => {
                  setDay(v);
                  const n = num(v);
                  if (Number.isInteger(n) && n >= 1) onChange({ start_tick: (n - 1) * TICKS_PER_DAY + part });
                }}
              />
            </Field>
            <Field label="At" htmlFor={`${id}-part`}>
              <select
                id={`${id}-part`}
                className="select"
                value={part}
                onChange={(e) => onChange({ start_tick: (dayOf(d.start_tick) - 1) * TICKS_PER_DAY + Number(e.target.value) })}
              >
                {PHASES.map((ph, i) => (
                  <option key={ph} value={i}>
                    {ph}
                  </option>
                ))}
              </select>
            </Field>
          </div>
          <Field
            label="Lasts (days)"
            htmlFor={`${id}-len`}
            error={problem && <ErrText {...problem} />}
            hint={`Ends ${tickLabel(Math.min(ticks, d.start_tick + d.duration) - 1).toLowerCase()}.`}
          >
            <Stepper
              id={`${id}-len`}
              value={lasts}
              min={0.25}
              describedBy={`${id}-len-msg`}
              labelLess="A day shorter"
              labelMore="A day longer"
              onChange={(v) => {
                setLasts(v);
                const n = num(v);
                if (n > 0 && Number.isInteger(n * TICKS_PER_DAY)) onChange({ duration: n * TICKS_PER_DAY });
              }}
            />
          </Field>
          <div className="acts">
            <button type="button" className="btn small" onClick={onMove}>
              <Icon name="move" small />
              Move
            </button>
            <button type="button" className="btn small" onClick={onRemove}>
              <Icon name="trash" small />
              Remove
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
