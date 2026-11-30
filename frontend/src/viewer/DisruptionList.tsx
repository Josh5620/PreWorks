import { dayOf, tickLabel, type CityMap, type ConfigDisruption } from '../api';
import { isActive } from '../lib/geometry';
import { disruptionTitle } from '../lib/names';
import { SIGN, SignIcon } from '../ui/Icons';

interface Props {
  map: CityMap;
  disruptions: ConfigDisruption[];
  tick: number;
  done: number;
  onJump: (tick: number) => void;
}

/** The run's disruptions in start order; each one jumps to when it starts. */
export default function DisruptionList(p: Props) {
  const list = [...p.disruptions].sort((a, b) => a.start_tick - b.start_tick);
  return (
    <section className="disruptions" aria-label="Disruptions">
      <h2>Disruptions</h2>
      {list.length === 0 ? (
        <p className="empty">This run has no disruptions.</p>
      ) : (
        <ul className="ruled">
          {list.map((d, i) => {
            const state = isActive(d, p.tick) ? 'On now' : p.tick < d.start_tick ? 'Not started' : 'Ended';
            return (
              <li key={i}>
                <button
                  type="button"
                  disabled={d.start_tick >= p.done}
                  aria-label={`Jump to the start of ${disruptionTitle(p.map, d)}, ${tickLabel(d.start_tick).toLowerCase()}`}
                  onClick={() => p.onJump(d.start_tick)}
                >
                  <SignIcon name={SIGN[d.kind]} />
                  <span className="what">
                    <b>{disruptionTitle(p.map, d)}</b>
                    <span>
                      Day {dayOf(d.start_tick)} to {dayOf(d.start_tick + d.duration - 1)}
                    </span>
                  </span>
                  <span className={state === 'On now' ? 'stateword on' : 'stateword'}>{state}</span>
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
