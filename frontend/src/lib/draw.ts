// Canvas painters for the road signs drawn on the map.
import { token } from './colour';

export type SignState = 'soon' | 'on' | 'ended';

function rr(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}
export { rr as roundRect };

function plateShadow(ctx: CanvasRenderingContext2D, on: boolean) {
  ctx.shadowColor = on ? 'rgba(16,42,76,.28)' : 'transparent';
  ctx.shadowBlur = on ? 4 : 0;
  ctx.shadowOffsetY = on ? 1.5 : 0;
}

/** Construction: an orange works diamond with a double ink edge and "!". */
export function diamond(ctx: CanvasRenderingContext2D, cx: number, cy: number, size: number, state: SignState) {
  const ink = token('--map-ink');
  ctx.save();
  ctx.globalAlpha = state === 'soon' ? 0.45 : 1;
  ctx.translate(cx, cy);
  ctx.rotate(Math.PI / 4);
  plateShadow(ctx, state !== 'soon');
  rr(ctx, -size / 2, -size / 2, size, size, size * 0.12);
  ctx.fillStyle = state === 'ended' ? '#fff' : token('--orange');
  ctx.fill();
  plateShadow(ctx, false);
  ctx.lineWidth = Math.max(1, size * 0.07);
  ctx.strokeStyle = ink;
  ctx.stroke();
  rr(ctx, -size * 0.4, -size * 0.4, size * 0.8, size * 0.8, size * 0.08);
  ctx.lineWidth = Math.max(0.6, size * 0.025);
  ctx.stroke();
  ctx.restore();
  ctx.save();
  ctx.globalAlpha = state === 'soon' ? 0.45 : 1;
  ctx.fillStyle = ink;
  ctx.strokeStyle = ink;
  if (state === 'ended') {
    ctx.lineWidth = size * 0.12;
    ctx.beginPath();
    ctx.moveTo(cx - size * 0.42, cy + size * 0.42);
    ctx.lineTo(cx + size * 0.42, cy - size * 0.42);
    ctx.stroke();
  } else {
    ctx.fillRect(cx - size * 0.055, cy - size * 0.3, size * 0.11, size * 0.36);
    ctx.beginPath();
    ctx.arc(cx, cy + size * 0.2, size * 0.065, 0, Math.PI * 2);
    ctx.fill();
  }
  ctx.restore();
}

/** Road closure: a red no-entry roundel (grey once ended). */
export function roundel(ctx: CanvasRenderingContext2D, cx: number, cy: number, r: number, state: SignState) {
  const c = state === 'ended' ? token('--ended') : token('--red');
  ctx.save();
  ctx.globalAlpha = state === 'soon' ? 0.45 : 1;
  plateShadow(ctx, state !== 'soon');
  ctx.beginPath();
  ctx.arc(cx, cy, r, 0, Math.PI * 2);
  ctx.fillStyle = '#fff';
  ctx.fill();
  plateShadow(ctx, false);
  ctx.lineWidth = r * 0.32;
  ctx.strokeStyle = c;
  ctx.beginPath();
  ctx.arc(cx, cy, r * 0.84, 0, Math.PI * 2);
  ctx.stroke();
  ctx.fillStyle = c;
  ctx.fillRect(cx - r * 0.5, cy - r * 0.14, r, r * 0.28);
  if (state === 'ended') {
    ctx.strokeStyle = token('--map-ink');
    ctx.lineWidth = r * 0.2;
    ctx.beginPath();
    ctx.moveTo(cx - r * 0.7, cy + r * 0.7);
    ctx.lineTo(cx + r * 0.7, cy - r * 0.7);
    ctx.stroke();
  }
  ctx.restore();
}

/** A striped board: yellow and black barrier at a closure's ends, red and white for a roadblock. */
export function board(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  w: number,
  h: number,
  colours: [string, string],
  state: SignState,
) {
  const m = Math.min(w, h);
  ctx.save();
  ctx.globalAlpha = state === 'soon' ? 0.45 : 1;
  plateShadow(ctx, state !== 'soon');
  rr(ctx, cx - w / 2, cy - h / 2, w, h, m * 0.18);
  ctx.fillStyle = state === 'ended' ? '#fff' : colours[0];
  ctx.fill();
  plateShadow(ctx, false);
  ctx.save();
  ctx.clip();
  if (state !== 'ended') {
    ctx.fillStyle = colours[1];
    const sw = m * 0.55;
    for (let k = -w * 2; k < w * 3; k += sw * 2) {
      ctx.beginPath();
      ctx.moveTo(cx - w / 2 + k, cy + h / 2);
      ctx.lineTo(cx - w / 2 + k + sw, cy + h / 2);
      ctx.lineTo(cx - w / 2 + k + sw + m, cy - h / 2);
      ctx.lineTo(cx - w / 2 + k + m, cy - h / 2);
      ctx.fill();
    }
  }
  ctx.restore();
  ctx.lineWidth = Math.max(1, m * 0.1);
  ctx.strokeStyle = token('--map-ink');
  rr(ctx, cx - w / 2, cy - h / 2, w, h, m * 0.18);
  ctx.stroke();
  if (state === 'ended') {
    ctx.lineWidth = m * 0.2;
    ctx.beginPath();
    ctx.moveTo(cx - w * 0.38, cy + h * 0.32);
    ctx.lineTo(cx + w * 0.38, cy - h * 0.32);
    ctx.stroke();
  }
  ctx.restore();
}

/** A small green number tag next to a disruption (the editor numbers them). */
export function numberTag(ctx: CanvasRenderingContext2D, cx: number, cy: number, n: number) {
  const s = 15;
  plateShadow(ctx, true);
  rr(ctx, cx - s / 2, cy - s / 2, s, s, 4);
  ctx.fillStyle = token('--map-action');
  ctx.fill();
  plateShadow(ctx, false);
  ctx.fillStyle = '#fff';
  ctx.font = `500 12px ${token('--mono')}`;
  ctx.textAlign = 'center';
  ctx.textBaseline = 'middle';
  ctx.fillText(String(n), cx, cy + 0.5);
  ctx.textAlign = 'start';
}

/** A dark sign label with a white keyline, e.g. "Most upset: …". Drawn at `y`, or at `below` if that would
 *  cover one of the `avoid` boxes ([x0, y0, x1, y1], e.g. disruption signs). Returns its box. */
export function signLabel(
  ctx: CanvasRenderingContext2D,
  text: string,
  x: number,
  y: number,
  maxX: number,
  avoid: [number, number, number, number][] = [],
  below = y,
): { x: number; y: number; w: number; h: number } {
  ctx.font = `500 12px ${token('--ui')}`;
  const w = ctx.measureText(text).width + 16;
  const h = 22;
  const px = Math.max(4, Math.min(maxX - w - 4, x));
  if (avoid.some((b) => px < b[2] && b[0] < px + w && y < b[3] && b[1] < y + h)) y = below;
  plateShadow(ctx, true);
  rr(ctx, px, y, w, h, 6);
  ctx.fillStyle = token('--callout');
  ctx.fill();
  plateShadow(ctx, false);
  ctx.strokeStyle = '#fff';
  ctx.lineWidth = 1;
  rr(ctx, px + 2.5, y + 2.5, w - 5, h - 5, 4);
  ctx.stroke();
  ctx.fillStyle = '#fff';
  ctx.textBaseline = 'middle';
  ctx.fillText(text, px + 8, y + h / 2 + 0.5);
  return { x: px, y, w, h };
}

/** Cut text into at most two lines that fit a width, the second ending in "…" if it had to stop
 *  (and "…”" when the text was a quotation, so the closing mark is kept). */
function twoLines(ctx: CanvasRenderingContext2D, text: string, max: number): string[] {
  const lines: string[] = [];
  let line = '';
  for (const word of text.split(/\s+/).filter(Boolean)) {
    const next = line ? `${line} ${word}` : word;
    if (line && ctx.measureText(next).width > max) {
      lines.push(line);
      line = word;
    } else line = next;
  }
  lines.push(line);
  const tail = text.endsWith('”') ? '…”' : '…';
  const fit = (l: string, more: boolean) => {
    if (!more && ctx.measureText(l).width <= max) return l;
    while (l && ctx.measureText(`${l}${tail}`).width > max) l = l.slice(0, -1);
    return `${l.trimEnd()}${tail}`;
  };
  return lines.length === 1 ? [fit(lines[0], false)] : [fit(lines[0], false), fit(lines[1], lines.length > 2)];
}

/** A pinned quote: a white box with the resident's latest words and a green leader line to their home. */
export function callout(
  ctx: CanvasRenderingContext2D,
  anchor: [number, number],
  title: string,
  quote: string | null,
  /** The canvas size; `left` is where the map starts, so the box stays clear of anything floating to its left. */
  bounds: { left?: number; w: number; h: number },
): void {
  const pad = 8;
  const gap = 40;
  const inner = 260 - pad * 2;
  const ui = token('--ui');
  ctx.save();
  ctx.font = `400 14px ${token('--voice')}`;
  const lines = quote ? twoLines(ctx, `“${quote}”`, inner) : [];
  const body = quote ? lines.map((l) => ctx.measureText(l).width) : [];
  ctx.font = `400 12px ${ui}`;
  const empty = 'No words yet at this moment.';
  if (!quote) body.push(ctx.measureText(empty).width);
  ctx.font = `500 12px ${ui}`;
  const w = Math.min(260, Math.ceil(Math.max(ctx.measureText(title).width, ...body)) + pad * 2);
  const h = pad + 16 + 2 + (quote ? lines.length * 18 : 16) + pad;
  // On the side of the home nearer the middle of the map, kept inside the map's part of the canvas.
  const left = bounds.left ?? 0;
  const right = anchor[0] < (left + bounds.w) / 2;
  const x = Math.max(left + 4, Math.min(bounds.w - w - 4, right ? anchor[0] + gap : anchor[0] - gap - w));
  const y = Math.max(4, Math.min(bounds.h - h - 4, anchor[1] - h / 2));
  const ex = right ? x : x + w;
  const ey = Math.max(y + 6, Math.min(y + h - 6, anchor[1]));
  const action = token('--map-action');
  ctx.strokeStyle = action;
  ctx.lineWidth = 1.5;
  ctx.beginPath();
  ctx.moveTo(ex, ey);
  ctx.lineTo(anchor[0], anchor[1]);
  ctx.stroke();
  plateShadow(ctx, true);
  rr(ctx, x + 0.5, y + 0.5, w - 1, h - 1, 6);
  ctx.fillStyle = '#fff';
  ctx.fill();
  plateShadow(ctx, false);
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.textBaseline = 'middle';
  ctx.fillStyle = token('--map-ink');
  ctx.fillText(title, x + pad, y + pad + 8);
  if (quote) {
    ctx.font = `400 14px ${token('--voice')}`;
    lines.forEach((l, k) => ctx.fillText(l, x + pad, y + pad + 18 + 9 + k * 18));
  } else {
    ctx.font = `400 12px ${ui}`;
    ctx.fillStyle = token('--map-ink-3');
    ctx.fillText(empty, x + pad, y + pad + 18 + 8);
  }
  ctx.restore();
}
