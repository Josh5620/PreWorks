import { useEffect, useMemo, useRef, useState } from 'react';
import type { ConfigDisruption } from '../api';
import { isActive, placesById, signTiles } from '../lib/geometry';
import type { WorstMoment } from '../lib/peek';
import { NO_WEBGL_TEXT, NoWebGL } from '../lib/town3d';
import { renderStill } from '../lib/town3d/still';
import { homeUpsetOf, streetHeat } from '../lib/upset';
import { useSize } from '../lib/useSize';

/** A small still of the town at one moment: homes ringed by upset, streets heated by time lost, and the signs up at that tick. */
export default function MiniTown({ moment, disruptions, label }: { moment: WorstMoment; disruptions: ConfigDisruption[]; label: string }) {
  const { map, tick, agents, homes, frame } = moment;
  const box = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const { w } = useSize(() => box.current);
  const [noGL, setNoGL] = useState(false);
  const places = useMemo(() => placesById(map), [map]);
  // keyed on content: a page that polls hands over an equal but new list every time, and each redraw is a full scene
  const disKey = JSON.stringify(disruptions);
  const signs = useMemo(() => disruptions, [disKey]); // eslint-disable-line react-hooks/exhaustive-deps

  const h = w ? (w * map.height) / map.width : 0;
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !w) return;
    const dpr = Math.min(devicePixelRatio, 2);
    delete canvas.dataset.ready;
    let image: HTMLCanvasElement;
    try {
      ({ image } = renderStill(
      map,
      {
        homeUpset: agents && homes ? homeUpsetOf(agents, homes) : undefined,
        heat: agents ? streetHeat(frame, agents.length) : undefined,
        signs: tick === null ? [] : signs.filter((d) => isActive(d, tick)).map((d) => ({ tiles: signTiles(d, places), kind: d.kind, state: 'on' as const })),
      },
      w,
      h,
      dpr,
      ));
    } catch (e) {
      if (!(e instanceof NoWebGL)) throw e;
      setNoGL(true);
      return;
    }
    setNoGL(false);
    canvas.width = image.width;
    canvas.height = image.height;
    canvas.getContext('2d')!.drawImage(image, 0, 0);
    canvas.dataset.ready = '1';
  }, [map, tick, agents, homes, frame, signs, places, w, h]);

  return (
    <div className="minitown" ref={box} style={{ aspectRatio: `${map.width} / ${map.height}` }}>
      <canvas ref={canvasRef} role="img" aria-label={label} data-tick={tick ?? ''} hidden={noGL} />
      {noGL && <p className="hintsign bad">{NO_WEBGL_TEXT}</p>}
    </div>
  );
}
