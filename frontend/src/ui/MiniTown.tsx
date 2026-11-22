import { useEffect, useMemo, useRef } from 'react';
import type { ConfigDisruption } from '../api';
import { isActive, placesById } from '../lib/geometry';
import type { WorstMoment } from '../lib/peek';
import { drawSigns, drawTown, fitView, palette, prepCanvas } from '../lib/town';
import { homeUpsetOf, streetHeat } from '../lib/upset';
import { useSize } from '../lib/useSize';

const INSETS = { top: 8, right: 8, bottom: 8, left: 8 };

/** A small still of the town at one moment: homes ringed by upset, streets heated by time lost, and the signs up at that tick. */
export default function MiniTown({ moment, disruptions, label }: { moment: WorstMoment; disruptions: ConfigDisruption[]; label: string }) {
  const { map, tick, agents, homes, frame } = moment;
  const box = useRef<HTMLDivElement>(null);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const { w } = useSize(() => box.current);
  const places = useMemo(() => placesById(map), [map]);

  const h = w ? (w * map.height) / map.width : 0;
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !w) return;
    const ctx = prepCanvas(canvas, w, h);
    const v = fitView(map, w, h, INSETS);
    const P = palette();
    drawTown(ctx, map, v, w, h, P, {
      homeUpset: agents && homes ? homeUpsetOf(agents, homes) : undefined,
      heat: agents ? streetHeat(frame, agents.length) : undefined,
    });
    if (tick !== null) {
      const up = disruptions.filter((d) => isActive(d, tick));
      drawSigns(ctx, map, v, P, up, places, () => 'on', false);
    }
  }, [map, tick, agents, homes, frame, disruptions, places, w, h]);

  return (
    <div className="minitown" ref={box} style={{ aspectRatio: `${map.width} / ${map.height}` }}>
      <canvas ref={canvasRef} role="img" aria-label={label} data-tick={tick ?? ''} />
    </div>
  );
}
